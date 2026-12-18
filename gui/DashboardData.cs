// Codex Auto Resume - the clock, the snapshot, and everything read out of a reply.
//
// One refresh at a time and one snapshot applied at a time, with the small readers that turn
// a reply's numbers into the words a row shows.

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Globalization;
using System.IO;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;
using System.Windows.Forms.Automation;

namespace CodexAutoResume
{
    internal sealed partial class SettingsForm
    {
        // ------------------------------------------------------------------ clock
        private void StartClock()
        {
            // Started again, the same clock: after a reopen whose new window never came up (FinishReopen).
            if (clock != null)
            {
                clock.Start();
                return;
            }
            clock = new Timer();
            clock.Interval = 1000;
            clock.Tick += delegate
            {
                ticks++;
                UpdateCountdowns();
                // v0.6.11: Show me what happens moves on, on the same clock its countdown is drawn by.
                DemoTick(Now());
                // The taskbar button asks again whether it may move - a Reduce motion saved, Windows' animation
                // effects, High Contrast or battery saver turned on or off - within a second of it (TaskbarMark.Sync).
                if (taskbar != null) taskbar.Sync();
                // Every second too, so a usage reset that passes while a row stays selected
                // makes Retry now available without waiting for the next read.
                UpdatePendingButtons();
                // v0.6.23: and Save's look, for an edit no editor's own event told (ShowSaveLook).
                ShowSaveLook();
                // The data every five seconds, the countdown every second. Nothing on the
                // Settings page is refreshed under a person who is editing it.
                if (ticks % 5 == 0 && currentPage != "settings")
                {
                    RefreshNow();
                    if (currentPage == "statistics") LoadStatistics();
                    // The watcher's report, read as the rest of the page is. Never the refresh: that is a request to
                    // GitHub, and only its button makes one.
                    if (currentPage == "diagnostics") LoadCompatibility();
                }
                // On the Settings page nothing is read under the person editing it, but a failure still is: from the
                // status alone, for the taskbar button and for seeing it (RefreshFailure, v0.6.8).
                else if (ticks % 5 == 0) RefreshFailure();
                // A language or theme changed elsewhere, or edits put back under a pending reopen.
                TickReopen();
            };
            clock.Start();
        }

        private void StopClock()
        {
            if (clock != null) clock.Stop();
        }

        // -------------------------------------------------------------- held still
        // For build/make_screenshots.py only: the window says when it may be photographed (Soft.StillReady).
        private Timer stillCheck;
        private int stillSince = -1;            // the clock's tick when everything was first found settled
        private readonly Stopwatch stillFor = new Stopwatch();

        /// Sets the event Soft.StillReady names once the page the window opened on holds still: that page is
        /// showing, every read it and the header asked for has been answered and applied - the settings and their
        /// editors, the Dashboard's snapshot, the page's own reads, the Preview - nothing is on its way on the
        /// bridge, nothing glides, and all of it has held for a quarter of a second and through one tick of the
        /// clock, which writes what a read brought into the countdowns and the header (UpdateCountdowns). Looked
        /// at on a timer, whose message Windows hands over only once every other one - each answer's
        /// BeginInvoke, each paint - has been handled. A window with no event named does none of this.
        private void WatchForStill()
        {
            if (Soft.StillReady == null || stillCheck != null || auditing) return;
            stillCheck = new Timer();
            stillCheck.Interval = 50;
            stillCheck.Tick += delegate
            {
                if (!Settled())
                {
                    stillSince = -1;
                    return;
                }
                if (stillSince < 0)
                {
                    stillSince = ticks;
                    stillFor.Restart();
                    return;
                }
                if (ticks == stillSince || stillFor.ElapsedMilliseconds < 250) return;
                stillCheck.Stop();
                try
                {
                    using (var ready = System.Threading.EventWaitHandle.OpenExisting(Soft.StillReady)) ready.Set();
                }
                catch (Exception) { }
            };
            stillCheck.Start();
        }

        /// A window build/capture_window.ps1 started is never made the foreground window: not as it opens, and not
        /// when the window in front of it closes, which Windows otherwise hands the foreground to. The capture tells
        /// the caption it is inactive (WM_NCACTIVATE), but its redraw of the frame paints the caption of a window
        /// that is in fact active as active again - which is what a Japanese Overview came out with when it was
        /// captured beside other windows. A person's window is never given a capture's event, and opens as always.
        /// v0.6.24 final: nor is a window the setup opens again after an update or a Repair (OpensBehind), which stands
        /// behind the setup's Finish page instead of hiding it.
        protected override bool ShowWithoutActivation
        {
            get { return Soft.StillReady != null || OpensBehind || base.ShowWithoutActivation; }
        }

        protected override CreateParams CreateParams
        {
            get
            {
                CreateParams created = base.CreateParams;
                if (Soft.StillReady != null) created.ExStyle |= 0x08000000;          // WS_EX_NOACTIVATE
                // v0.6.24: made at the size its ClientSize says, with no Windows caption (Chrome.Uncaption).
                // v0.6.24 W5: with no frame at all while its outer corner is its own.
                Chrome.Uncaption(created, ClientSize, chrome != null && chrome.Frameless);
                return created;
            }
        }

        /// A window build/capture_window.ps1 started answers no pointer: from before its first control is made, the
        /// thread's message loop drops every move, press, wheel, hover and leave of the mouse in its client area and
        /// every move over its frame, so a pointer that stands or passes over it changes nothing drawn. Windows hands
        /// a window that appears under a pointer standing still a move of its own (SoftDropList.Moved says so
        /// too), and the card or the scroll bar under it took its hover: the Settings pictures of v0.6.11-beta.3 show
        /// the Custom message card hovered, and pictures made twice differed by where somebody had left the mouse.
        /// A press on the frame still goes through, so the window can still be moved or closed by hand. A person's
        /// window is never given a capture's event, and answers the mouse as always. Called by Program.Main.
        internal static void ShutOutPointer()
        {
            if (Soft.StillReady == null || pointerShut != null) return;
            pointerShut = new PointerShut();
            Application.AddMessageFilter(pointerShut);
        }

        private static PointerShut pointerShut;

        private sealed class PointerShut : IMessageFilter
        {
            public bool PreFilterMessage(ref Message m)
            {
                int message = m.Msg;
                return (message >= 0x0200 && message <= 0x020E)      // WM_MOUSEMOVE to WM_MOUSEHWHEEL: moves, presses, wheels
                    || message == 0x02A1 || message == 0x02A3          // WM_MOUSEHOVER, WM_MOUSELEAVE
                    || message == 0x00A0 || message == 0x02A0 || message == 0x02A2;   // WM_NCMOUSEMOVE, WM_NCMOUSEHOVER, WM_NCMOUSELEAVE
            }
        }

        /// Whether the page the window opened on is drawn from every answer it asked for, and nothing is moving.
        private bool Settled()
        {
            if (!shown || currentPage != firstPage) return false;
            if (!settingsRead || readingSettings || reopening || pendingSchema != null || buildQueued) return false;
            if (busy > 0 || refreshing || loadingStats || loadingCompat || readingFailure || acknowledging) return false;
            if (bridge.InFlight > 0 || Transition.Moving > 0) return false;
            if (previewTimer != null && previewTimer.Enabled) return false;
            if (firstPage == "settings") return previewToken > 0;
            if (snapshot == null) return false;
            if (firstPage == "statistics") return statsToken > 0;
            if (firstPage == "diagnostics") return compatView != null || compatUnreadable;
            return true;
        }

        // A read for its own sake: the clock, a page switch, F5.
        private void RefreshNow()
        {
            Reread(false);
        }

        // A read after this window changed something. If a read is already in flight it may
        // have started before that change, so its answer is thrown away and a new read made.
        private void RefreshAfterChange()
        {
            Reread(true);
        }

        private void Reread(bool afterChange)
        {
            if (refreshing)
            {
                if (afterChange) refreshAgain = true;
                return;
            }
            refreshing = true;
            refreshAgain = false;
            System.Threading.ThreadPool.QueueUserWorkItem(delegate
            {
                Dictionary<string, object> reply = null;
                try { reply = bridge.Call("dashboard", null); }
                catch (Exception) { reply = null; }
                MethodInvoker apply = delegate
                {
                    refreshing = false;
                    if (refreshAgain)
                    {
                        refreshAgain = false;
                        Reread(false);
                        return;
                    }
                    if (Ok(reply))
                    {
                        snapshotAge.Restart();
                        ApplySnapshot(reply);
                    }
                    else MarkUnavailable();
                };
                try { if (IsHandleCreated && !IsDisposed) BeginInvoke(apply); }
                catch (Exception) { refreshing = false; refreshAgain = false; }
            });
        }

        // -------------------------------------------------------------- json access
        // Every read of a reply goes through these: a key the local service did not send is
        // an absent value here, never a KeyNotFoundException in a paint or a timer.
        private static object Get(Dictionary<string, object> map, string key)
        {
            object value;
            return map != null && map.TryGetValue(key, out value) ? value : null;
        }

        private static bool Ok(Dictionary<string, object> reply)
        {
            return reply != null && Equals(Get(reply, "ok"), true);
        }

        private static double Number(Dictionary<string, object> map, string key)
        {
            object value = Get(map, key);
            return value is double ? (double)value : 0;
        }

        private static int Whole(object value)
        {
            return value is double ? (int)(double)value : 0;
        }

        /// v0.6.26: what the watcher's own judge says of Codex (domain/public.py self_check), for the Diagnostics callout:
        /// why recovery cannot work here, in the words of its rule - or "" while it says nothing.
        private string CodexNote(Dictionary<string, object> watcher)
        {
            var lines = new List<string>();
            string word = Blocked(watcher);
            string rule = word == null ? null : word.Substring(word.IndexOf(':') + 1);
            if (rule == "held_elsewhere")
                lines.Add(S("selfcheck.held_elsewhere", "Codex changed how it runs, so this product cannot tell whether a conversation is open. Nothing is sent. Export Diagnostics and report it."));
            else if (rule == "locks_unread")
                lines.Add(S("selfcheck.locks_unread", "Codex no longer shows which conversations are open in the way this product reads. Nothing is sent. Export Diagnostics and report it."));
            else if (rule == "stale_database")
                lines.Add(S("selfcheck.stale_database", "Codex keeps its conversations in a database this product does not read, so recovery cannot work here. Nothing is sent. Export Diagnostics and report it."));
            else if (rule == "usage_protocol")
                lines.Add(S("selfcheck.usage_protocol", "For half an hour Codex has answered usage reads in a way this version does not know, so recoveries wait. Nothing is sent. Export Diagnostics and report it."));
            else if (rule == "history_unreadable")
                lines.Add(S("selfcheck.history_unreadable", "Codex's history can no longer be read, so new interruptions are not being detected. Export Diagnostics and report it."));
            else if (rule == "engine_missing")
                lines.Add(S("selfcheck.engine_missing", "The Codex engine could not be found or checked, so nothing can be recovered."));
            // #10: the newest error code Codex reported in the last day that this version does not know, and how many.
            var check = Map(watcher, "self_check");
            string code = Str(Map(check, "unknown_error"), "code");
            if (code != null)
                lines.Add(S("selfcheck.unknown_error", "Codex reported an error this version does not know: {code} ({n} in the last day). It is not recovered.",
                            "code", code)
                          .Replace("{n}", Mirror.Embed(((int)Number(Map(check, "unknown_error"), "count"))
                                                       .ToString(CultureInfo.CurrentCulture))));
            // v0.6.27 beta.2 (NU5): a label of Codex's (a thread_source or an originator) this version does not know, seen on
            // conversations it passed over in the last day. The bridge says it in the interface language (`text`), so this
            // line holds no word of its own; the advanced edition's names the capability that takes such conversations up.
            string label = Str(Map(check, "unknown_label"), "text");
            if (!string.IsNullOrEmpty(label))
                lines.Add(label);
            // #6: Codex runs in a layout this version has not been tested on, found when its version changed.
            string version = Str(check, "layout_untested");
            if (version != null)
                lines.Add(S("selfcheck.layout_untested", "Codex {version} runs in a layout this version has not been tested on.",
                            "version", version));
            // #11: since this product's own update, no look has matched the app's server, where the version before did.
            string updated = Str(check, "updated_from");
            if (updated != null)
                lines.Add(S("selfcheck.unpaired_after_update", "Since this product was updated from {version}, it has not matched the Codex app's server, which that version did.",
                            "version", updated));
            return string.Join(Environment.NewLine, lines.ToArray());
        }

        private static string Str(Dictionary<string, object> map, string key)
        {
            return Get(map, key) as string;
        }

        private static List<object> Items(Dictionary<string, object> map, string key)
        {
            return Get(map, key) as List<object>;
        }

        private static Dictionary<string, object> Map(Dictionary<string, object> map, string key)
        {
            return Get(map, key) as Dictionary<string, object>;
        }

        private static double Now()
        {
            if (Soft.StillNow > 0) return Soft.StillNow + renderClock;   // held still for a picture, or a motion's frame
            if (Mirror.HeldNow > 0) return Mirror.HeldNow;      // held still for the mirror audit's two layouts
            return (DateTime.UtcNow - new DateTime(1970, 1, 1, 0, 0, 0, DateTimeKind.Utc)).TotalSeconds;
        }

        // -------------------------------------------------------------------- words
        private string Countdown(double seconds)
        {
            int total = Math.Max(0, (int)seconds);
            int hours = total / 3600, minutes = (total % 3600) / 60, secs = total % 60;
            if (hours > 0) return string.Format(CultureInfo.InvariantCulture, "{0}:{1:00}:{2:00}", hours, minutes, secs);
            if (minutes > 0) return string.Format(CultureInfo.InvariantCulture, "{0}:{1:00}", minutes, secs);
            return S("time.seconds", "{n}s", "n", secs);
        }

        private string Duration(double seconds)
        {
            // How long something took: "9m 20s", not the "9:20" a countdown would show,
            // which reads as a time of day.
            int total = Math.Max(0, (int)Math.Round(seconds));
            if (total < 60) return S("time.seconds", "{n}s", "n", total);
            if (total < 3600)
                return S("time.minutes", "{n}m", "n", total / 60) +
                       (total % 60 == 0 ? "" : " " + S("time.seconds", "{n}s", "n", total % 60));
            return S("time.hours", "{n}h", "n", total / 3600) +
                   ((total % 3600) / 60 == 0 ? "" : " " + S("time.minutes", "{n}m", "n", (total % 3600) / 60));
        }

        private string Age(double seconds)
        {
            // How long ago, in the largest unit that is not zero. A countdown is read to
            // the second; an age of "26:04:11" is not read at all.
            int total = Math.Max(0, (int)seconds);
            if (total < 5) return S("time.just_now", "just now");
            if (total < 60) return S("time.ago", "{time} ago", "time", S("time.seconds", "{n}s", "n", total));
            if (total < 3600) return S("time.ago", "{time} ago", "time", S("time.minutes", "{n}m", "n", total / 60));
            if (total < 86400) return S("time.ago", "{time} ago", "time", S("time.hours", "{n}h", "n", total / 3600));
            return S("time.ago", "{time} ago", "time", S("time.days", "{n}d", "n", total / 86400));
        }

        private static string When(double stamp)
        {
            if (stamp <= 0) return "";
            return OnTheClock(stamp).ToString("yyyy-MM-dd HH:mm", CultureInfo.InvariantCulture);
        }

        /// A moment as the clock shows it: this PC's time - and, in a picture whose clock is pinned
        /// (Soft.StillClock), as far from the pinned moment as it is from the one the window is told it
        /// is (Soft.StillNow), in UTC, so the picture prints the same dates and times whenever and
        /// wherever it is taken.
        private static DateTime OnTheClock(double stamp)
        {
            DateTime epoch = new DateTime(1970, 1, 1, 0, 0, 0, DateTimeKind.Utc);
            if (Soft.StillClock > 0) return epoch.AddSeconds(stamp - Soft.StillNow + Soft.StillClock);
            return epoch.AddSeconds(stamp).ToLocalTime();
        }

        /// v0.6.11: a watcher that is not running, as it ended (control/watcher.how_it_ended): stopped by the memory guard,
        /// or stopped unexpectedly in this sign-in; otherwise "not running", as it always said. With when (`when`) as the
        /// panel says it (panel.js stoppedFact), for Diagnostics, whose facts wrap; without it for Right now, whose facts
        /// stay one line in every language and state (tests/test_gui_layout.py) - its Last check, under the Watcher,
        /// says when the watcher last looked, which is when it stopped.
        private string StoppedText(Dictionary<string, object> watcher, bool when)
        {
            string ended = Str(watcher, "ended");
            double at = Number(watcher, "ended_at");
            if (at > 0 && ended == "unexpected")
                return when ? S("diag.stopped_unexpectedly", "stopped unexpectedly at {time}", "time", ClockTime(at))
                            : S("overview.stopped_unexpectedly", "stopped unexpectedly");
            if (at > 0 && ended == "memory_guard")
                return when ? S("diag.stopped_memory_guard", "stopped by the memory guard at {time}", "time", ClockTime(at))
                            : S("overview.stopped_memory_guard", "stopped by the memory guard");
            return S("diag.not_running", "not running");
        }

        /// A moment later today as the clock shows it, and any other with its date (v0.6.11): when a
        /// postponement or quiet hours end.
        private static string ClockTime(double stamp)
        {
            if (stamp <= 0) return "";
            DateTime local = OnTheClock(stamp);
            return local.Date == OnTheClock(Now()).Date ? local.ToString("HH:mm", CultureInfo.InvariantCulture)
                                                        : When(stamp);
        }

        private string Ago(double stamp)
        {
            if (stamp <= 0) return S("time.never", "never");
            return Age(Now() - stamp);
        }

        // ------------------------------------------------------------ usage (v0.6.11)
        /// A usage window's length, named as the popup (ui/words.window_name) and the panel (windowName) name it.
        private string WindowName(object minutes)
        {
            double value = minutes is double ? (double)minutes : 0;
            if (value <= 0 || value != Math.Floor(value)) return S("usage.limit", "limit");
            int whole = (int)value;
            if (whole == 10080) return S("usage.weekly", "weekly");
            if (whole % 1440 == 0) return S("usage.days", "{n}-day", "n", whole / 1440);
            if (whole % 60 == 0) return S("usage.hours", "{n}-hour", "n", whole / 60);
            return S("usage.minutes", "{n}-minute", "n", whole);
        }

        /// v0.6.24 final (the maintainer, 2026-11-18): what is LEFT of a window, as every surface says it (ui/words.left) - 100
        /// minus the whole share used, so 0 only where it is used up (99.6 used leaves 1), and 0 above 100.
        internal static int UsageLeft(double used)
        {
            if (double.IsNaN(used)) used = 0;
            return 100 - (used >= 100 ? 100 : (int)Math.Floor(Math.Max(0, used)));
        }

        /// The last usage reading in one line - each window's length, share left and reset, and how long ago it was read - as
        /// the popup and the panel say it; null until usage has been read.
        private string UsageLine(Dictionary<string, object> reading)
        {
            var windows = Items(reading, "windows");
            double at = Number(reading, "read_at");
            if (windows == null || windows.Count == 0 || at <= 0) return null;
            var parts = new List<string>();
            foreach (object entry in windows)
            {
                var window = entry as Dictionary<string, object>;
                if (window == null) continue;
                double used = Number(window, "used_percent"), reset = Number(window, "reset_at");
                string share = UsageLeft(used).ToString(CultureInfo.InvariantCulture);
                string text = reset > 0
                    ? S("usage.window_resets", "{window} {percent}% left, resets {time}").Replace("{time}", Mirror.Embed(ClockTime(reset)))
                    : S("usage.window", "{window} {percent}% left");
                parts.Add(text.Replace("{window}", WindowName(Get(window, "window_minutes"))).Replace("{percent}", Mirror.Embed(share)));
            }
            if (parts.Count == 0) return null;
            return S("usage.line", "Codex usage, read {age}: {windows}").Replace("{age}", Age(Now() - at))
                                                                       .Replace("{windows}", string.Join(" · ", parts.ToArray()));
        }

        /// v0.6.11: the Overview's line under what is waiting: that the watcher keeps this PC awake while a task waits, from
        /// when - only while it runs - and then the last usage reading (UsageLine), one after the other in one line; ""
        /// when neither is so. Keeping awake is said first: it is what the watcher is doing now, the reading what it last
        /// read.
        private string WaitingLine(Dictionary<string, object> watcher, object running)
        {
            var parts = new List<string>();
            double awake = Number(watcher, "awake_since");
            if (awake > 0 && Equals(running, true))
                parts.Add(S("overview.awake", "Keeping this PC awake while tasks wait, since {time}", "time", ClockTime(awake)));
            string usage = UsageLine(Map(watcher, "usage"));
            if (usage != null) parts.Add(usage);
            return string.Join(" · ", parts.ToArray());
        }

        /// The waiting line on the Overview, one line that ends in an ellipsis where it does not fit - its whole text its
        /// tooltip - and whole on Diagnostics, "-" there when there is none.
        private void ShowWaitingLine(string whole)
        {
            ShowWaitingLine(whole, true, true);
        }

        /// v0.6.23: the line on the Overview (`overview`) and on Diagnostics (`diagnostics`), either or both.
        private void ShowWaitingLine(string whole, bool overview, bool diagnostics)
        {
            if (usageLine != null && overview)
            {
                usageLine.Text = whole;
                if (lineTip != null) lineTip.SetToolTip(usageLine, whole.Length > 0 ? whole : null);
            }
            if (diagWaiting != null && diagnostics) diagWaiting.Text = whole.Length > 0 ? whole : "-";
        }

        /// A weekly window the last reading found used up, with the day and time it resets - what a usage limit then waits
        /// for, whatever else is used up beside it; null when no weekly window is, or its reset was not said. A reset
        /// already past says nothing: the reading is older than it, and what it found is no longer so - it is never told
        /// as current (J7). The usage line under it still says what was read, with its age.
        private string WeeklyBlock(Dictionary<string, object> reading)
        {
            double latest = 0;
            foreach (object entry in Items(reading, "windows") ?? new List<object>())
            {
                var window = entry as Dictionary<string, object>;
                if (window == null || Number(window, "window_minutes") < 10080 || Number(window, "used_percent") < 100) continue;
                latest = Math.Max(latest, Number(window, "reset_at"));
            }
            if (latest <= Now()) return null;
            return S("usage.weekly_block", "The weekly limit is used up. It resets {time}.", "time", When(latest));
        }

        private string Conversation(Dictionary<string, object> row)
        {
            string name = Str(row, "name") ?? Str(row, "project") ?? Str(row, "cwd_basename");
            string thread = Str(row, "thread_id") ?? "";
            return name ?? (thread.Length >= 8 ? thread.Substring(0, 8) : thread);
        }

        /// v0.6.15-beta: a row's label line in Pending and History - its conversation and, with more than one Codex home
        /// watched, the alias of the one a record of another home is of (`home`, null with the default alone).
        private string Labelled(Dictionary<string, object> row)
        {
            string home = Str(row, "home");
            return string.IsNullOrEmpty(home) ? Conversation(row) : Conversation(row) + " · " + home;
        }

        private string CodeLabel(Dictionary<string, object> row)
        {
            string code = Str(row, "code") ?? Str(row, "state") ?? "";
            var parts = new List<string>();
            parts.Add(S("code." + code, code.Replace('_', ' ')));
            var overlays = Items(row, "overlays");
            if (overlays != null)
                foreach (object overlay in overlays)
                    parts.Add(S("overlay." + overlay, Convert.ToString(overlay).Replace('_', ' ')));
            // v0.6.11: observe only, and every other check passed - when it would have been sent.
            double would = Number(row, "would_send_at");
            if (would > 0) parts.Add(S("code.would_send", "would have been sent {time}", "time", ClockTime(would)));
            return string.Join(" · ", parts.ToArray());
        }

        private string KindLabel(Dictionary<string, object> row)
        {
            // The reason's own name, as the notifications and the popup say it.
            string category = Str(row, "category") ?? "";
            string kind = S("reason." + category, S("field.recover_" + category, category.Replace('_', ' ')));
            // v0.6.11: the tokens its conversation had used, where the context-cost guard read them.
            object tokens = Get(row, "context_tokens");
            if (tokens is double)
                kind += " · " + S("pending.tokens", "{n} tokens used", "n",
                                  ((long)(double)tokens).ToString("N0", CultureInfo.CurrentCulture));
            return kind;
        }

        private static bool HasOverlay(Dictionary<string, object> row, string name)
        {
            var overlays = Items(row, "overlays");
            if (overlays != null)
                foreach (object overlay in overlays)
                    if (Convert.ToString(overlay) == name) return true;
            return false;
        }

        /// v0.6.19: Pending and History filled again from the snapshot last read, as ApplySnapshot fills them - when the rows
        /// the advanced edition joins to them (ListRowsJoined) changed between two snapshots.
        private void RefillLists()
        {
            if (snapshot == null) return;
            if (pendingList != null && !Unreadable(snapshot, "pending"))
            {
                FillList(pendingList, WithDemo(Items(snapshot, "pending"), demoPending, false), true);
                pendingEmpty.Visible = pendingList.Items.Count == 0;
            }
            if (historyList != null && !Unreadable(snapshot, "history"))
            {
                FillList(historyList, WithDemo(Items(snapshot, "history"), demoHistory, true), false);
                ShowHistoryEmpty();
            }
        }

        /// v0.6.19: whether a list row is one of the edition's own rather than a recovery (RowKindKey).
        private static bool EditionRow(Dictionary<string, object> row)
        {
            return !string.IsNullOrEmpty(Str(row, RowKindKey));
        }

        /// What a list row is known by across fills: a recovery's interruption id, or an edition row's key.
        private static string ListRowId(Dictionary<string, object> row)
        {
            return Str(row, "interruption_id") ?? Str(row, RowKeyKey);
        }

        /// How many rows of `list` are recoveries a person can act on - not Show me what happens' made-up one, nor a row of
        /// the edition's own: what Cancel all, Rescan and Clear history act on.
        private static int RecoveryRows(ListView list)
        {
            int found = 0;
            if (list == null) return 0;
            foreach (ListViewItem item in list.Items)
            {
                var row = item.Tag as Dictionary<string, object>;
                if (row != null && !IsDemo(row) && !EditionRow(row)) found++;
            }
            return found;
        }

        private static bool ThreadOn(Dictionary<string, object> row)
        {
            object value = Get(row, "thread_enabled");
            return value == null || Equals(value, true);
        }

        // ------------------------------------------------------------ snapshot use
        private void ApplySnapshot(Dictionary<string, object> reply)
        {
            snapshot = reply;
            // v0.6.23: written with every page's layout held, and each page laid out once after (HoldPages).
            List<Control> held = HoldPages();
            // v0.6.27-beta.2 (seat skel): the first snapshot is here - its skeleton goes as what it says is written.
            snapshotSkeleton.End();
            try
            {
                var status = Map(reply, "status");
                // Only the pages built so far have anything to write to. A page built later is handed
                // this same snapshot when it is (PageFor), so every part below checks for its page.
                if (status != null)
                {
                    ApplyStatus(status, null);
                    var watcher = Map(status, "watcher");
                    bool enabled = Equals(Get(status, "enabled"), true);
                    shownEnabled = enabled;
                    bool upgrade = Equals(Get(status, "upgrade_pending"), true);
                    // v0.6.11: the administrator's policy keys in force, by name (managed.py); none, and
                    // the status carries no list and nothing below says anything it did not.
                    var managed = new List<string>();
                    foreach (object code in Items(status, "managed") ?? new List<object>())
                        if (code is string) managed.Add((string)code);
                    updatesManaged = managed.Contains("DisableUpdateCheck");
                    // v0.6.11: observe only is on, but nothing is sent - said where on is.
                    string recovery = !enabled ? (managed.Contains("DisableAutoResume")
                                                  ? S("overview.off_managed", "paused by your administrator")
                                                  : S("overview.off", "paused"))
                                    : Equals(Get(status, "observe_only"), true) ? S("overview.observe_only", "observe only")
                                    : S("overview.on", "on");
                    // and that some settings are an administrator's, said after whatever the state is.
                    if (managed.Count > 0 && !(!enabled && managed.Contains("DisableAutoResume")))
                        recovery = S("overview.managed", "{state} · managed by your administrator", "state", recovery);
                    object running = Get(status, "watcher_running");
                    string watcherText = running == null ? S("diag.unknown", "unknown")
                                       : !Equals(running, true) ? StoppedText(watcher, false)
                                       : Equals(Get(watcher, "ticking"), false) ? S("diag.not_responding", "not responding")
                                       : S("diag.running", "running");
                    // Diagnostics says a stop with when; Right now without it (StoppedText).
                    string watcherFull = running != null && !Equals(running, true) ? StoppedText(watcher, true) : watcherText;
                    string engine = Str(watcher, "engine_state") ?? "unknown";
                    string engineText = S("engine." + engine, engine);
                    double last = Number(watcher, "last_tick_at");
                    // v0.6.11: under what is waiting, the last usage reading - and before it that the watcher keeps this PC
                    // awake while a task waits - in one line, whole in its tooltip and on Diagnostics (WaitingLine).
                    ShowWaitingLine(WaitingLine(watcher, running), usageLine != null && Writes("overview"),
                                    diagWaiting != null && Writes("diagnostics"));
                    if (nowRecovery != null && Writes("overview"))
                    {
                        nowRecovery.Text = recovery;
                        nowWatcher.Text = watcherText;
                        nowEngine.Text = engineText;
                        nowLastCheck.Text = Ago(last);
                    }
                    if (diagVersion != null && Writes("diagnostics"))
                    {
                        ShowVersion(diagVersion, status);
                        diagWatcher.Text = watcherFull;
                        diagEngine.Text = engineText;
                        diagLastCheck.Text = Ago(last);
                        // v0.6.11: the most private memory the watcher committed, in whole MB, rounded up (memguard.mib).
                        double peak = Number(watcher, "memory_peak");
                        diagMemory.Text = peak > 0 ? S("diag.memory_mb", "{n} MB", "n",
                                                       Math.Ceiling(peak / (1024.0 * 1024.0)).ToString("0", CultureInfo.InvariantCulture))
                                                   : "-";
                        // Diagnostics names the keys themselves, as a person reads them in the registry.
                        diagRecovery.Text = managed.Count > 0 ? recovery + " (" + string.Join(", ", managed.ToArray()) + ")" : recovery;
                        if (updateButton != null) updateButton.Enabled = busy == 0 && !updatesManaged;
                        if (versionsButton != null) versionsButton.Enabled = busy == 0 && !updatesManaged;
                        if (updatesManaged) diagUpdate.Text = S("diag.update_managed", "turned off by your administrator");
                        diagStartup.Text = Equals(Get(status, "startup_enabled"), true) ? S("diag.yes", "yes") : S("diag.no", "no");
                        diagUpgrade.Text = upgrade ? S("diag.upgrade_pending", "An older watcher still owns the state; finish by restarting the watcher") : "";
                        diagCodexNote.Text = CodexNote(watcher);
                    }
                }
                UpdateToggle();

                // A part that could not be read is shown as unreadable, never as empty. "Nothing
                // is waiting" over a list that could not be read is the one wrong answer this page
                // must not give - recoveries may well be waiting, and an older watcher may still
                // be sending them.
                string unreadable = UnreadableReason(status);
                var week = Map(reply, "week");
                if (weekDetected != null && Writes("overview"))
                {
                    if (week != null)
                    {
                        var outcomes = Map(week, "outcomes");
                        weekDetected.Text = ((int)Number(week, "interruptions_detected")).ToString(CultureInfo.CurrentCulture);
                        weekSent.Text = ((int)Number(week, "continuations_submitted")).ToString(CultureInfo.CurrentCulture);
                        weekRecovered.Text = ((int)Number(outcomes, "recovered")).ToString(CultureInfo.CurrentCulture);
                        weekSuccess.Text = Rate(week);
                    }
                    else
                    {
                        weekDetected.Text = weekSent.Text = weekRecovered.Text = weekSuccess.Text = "-";
                    }
                }
                bool pending = pendingList != null && Writes("pending");
                if (pending)
                {
                    if (Unreadable(reply, "pending")) ShowUnreadableList(pendingList, pendingEmpty, unreadable);
                    else
                    {
                        FillList(pendingList, WithDemo(Items(reply, "pending"), demoPending, false), true);
                        pendingEmpty.Text = S("pending.empty", "Nothing is waiting");
                        pendingEmpty.Visible = pendingList.Items.Count == 0;
                    }
                }
                bool historyUnreadable = Unreadable(reply, "history");
                bool history = historyList != null && Writes("history");
                if (history)
                {
                    if (historyUnreadable) ShowUnreadableList(historyList, historyEmpty, unreadable);
                    else
                    {
                        FillList(historyList, WithDemo(Items(reply, "history"), demoHistory, true), false);
                        ShowHistoryEmpty();
                    }
                }
                if (recentGrid != null && Writes("overview"))
                {
                    if (historyUnreadable) ClearRecent(unreadable);
                    else FillRecent(Items(reply, "history"));
                }
                // A Retry now note belongs to one record; once that record has left Pending -
                // sent, finished or cancelled - the note no longer describes anything on screen.
                if (pending)
                {
                    if (pendingNoteFor != null && pendingNoteFor != BulkNote && !Contains(pendingList, pendingNoteFor))
                        pendingNoteFor = null;
                    ShowPendingNote();
                    ShowExplain();
                }
                UpdateCountdowns();
                if (pending) UpdatePendingButtons();
                if (history) UpdateHistoryButtons();
                SnapshotApplied(reply);
                // v0.6.23: a row's dialog the popup asked for, against the rows just read (TakeRowAsked) - only when this
                // read was written into Pending; otherwise the request waits for the write that is.
                if (pending) TakeRowAsked();
            }
            finally { LayOutHeld(held); }
        }

        /// Whether one part of a snapshot came back as an error rather than as data.
        ///
        /// Each part of the Overview is read on its own and fails on its own, which is the
        /// point: a history query that cannot run should not cost the pending list. The
        /// distinction that matters is between "there is nothing" and "this could not be
        /// read", because the first is an answer and the second is not - and showing the
        /// first when the second is true tells somebody nothing is waiting while recoveries
        /// wait, which is the one wrong thing this page can say.
        internal static bool Unreadable(Dictionary<string, object> reply, string part)
        {
            return reply != null && reply.ContainsKey(part + "_error");
        }

        private static void ShowUnreadable(ListView list, Label empty, string reason)
        {
            AllRows(list);
            list.Items.Clear();
            empty.Text = reason;
            empty.Visible = true;
        }

        /// The same, and the columns fitted again: with no rows there are no cells to keep room for, and the columns
        /// share the list's width by their headings (FitColumns).
        private void ShowUnreadableList(ListView list, Label empty, string reason)
        {
            filled.Remove(list);            // it no longer holds the records the signature describes
            ShowUnreadable(list, empty, reason);
            MeasureCells(list);
            if (list == pendingList) FollowResumeSwitches();
        }

        private void MarkUnavailable()
        {
            // The same unavailable state the header shows when the status cannot be read,
            // and nothing drawn from data that is no longer being read: no countdown, and no
            // list whose rows an action could be taken on. Keeping the last good snapshot on
            // screen said "watching, recovery on" for as long as the reads kept failing.
            snapshot = null;
            // v0.6.27-beta.2 (seat skel): the first read failed - its skeleton goes, and the page says so.
            snapshotSkeleton.End();
            shownEnabled = null;
            stateDot.State = "idle";
            lightBefore = "idle";
            TellTaskbar(null, null, 0);
            headline.Text = S("status.unavailable", "Status unavailable");
            detail.Text = S("status.unavailable_detail", "Settings can still be changed and saved");
            header.Invalidate(true);
            // Only the pages built so far have labels; a page built later starts from its own
            // placeholders, which say no more than these do.
            string unknown = S("diag.unknown", "unknown");
            foreach (Label label in new[] { nowRecovery, nowWatcher, nowEngine, nowLastCheck,
                                            diagWatcher, diagEngine, diagLastCheck, diagRecovery })
                if (label != null) label.Text = unknown;
            string unreadable = S("pending.unavailable", "This cannot be read right now");
            if (pendingList != null) ShowUnreadableList(pendingList, pendingEmpty, unreadable);
            if (historyList != null) ShowUnreadableList(historyList, historyEmpty, unreadable);
            if (recentGrid != null) ClearRecent(unreadable);
            if (waitingLine != null)
            {
                waitingLine.Text = unreadable;
                nextLine.Text = "";
                runningLine.Text = "";
            }
            // v0.6.11: nor that the watcher keeps this PC awake, nor a reading whose age would stand still.
            ShowWaitingLine("");
            // The week's figures and the Statistics page are read the same way and have
            // failed the same way; left as they were, they would be the last good answer
            // under a header that says the state cannot be read.
            if (weekDetected != null) weekDetected.Text = weekSent.Text = weekRecovered.Text = weekSuccess.Text = "-";
            MarkStatisticsUnavailable();
            pendingNoteFor = null;
            if (pendingNote != null) SetNote(pendingNote, "");
            ShowExplain();
            UpdatePendingButtons();
            UpdateHistoryButtons();
            UpdateToggle();
            SnapshotApplied(null);
        }

        /// Why a part of a snapshot says nothing: an older watcher still owns the state, or the
        /// part could not be read.
        private string UnreadableReason(Dictionary<string, object> status)
        {
            return Equals(Get(status, "upgrade_pending"), true)
                 ? S("diag.upgrade_pending", "An older watcher still owns the state; finish by restarting the watcher")
                 : S("pending.unavailable", "This cannot be read right now");
        }

        private string Rate(Dictionary<string, object> stats)
        {
            object rate = Get(stats, "success_rate");
            if (rate is double)
                return ((int)Math.Round((double)rate * 100)).ToString(CultureInfo.CurrentCulture) + "%";
            return S("overview.not_enough", "not enough data yet");
        }

        private static bool Contains(ListView list, string interruptionId)
        {
            AllRows(list);
            foreach (ListViewItem item in list.Items)
                if (Str(item.Tag as Dictionary<string, object>, "interruption_id") == interruptionId) return true;
            return false;
        }

        // The cells of one row. Null where a cell is written elsewhere: the countdown column
        // is kept by the clock.
        private string[] Cells(Dictionary<string, object> row, bool pending)
        {
            string[] cells = pending
                ? new[] { Labelled(row), CodeLabel(row), KindLabel(row), null, Attempts(row), "" }
                : new[] { Labelled(row), CodeLabel(row), KindLabel(row),
                          Mirror.Embed(When(Number(row, "detected_at"))), Mirror.Embed(When(Number(row, "outcome_at"))) };
            CellsWritten(row, pending, cells);
            return cells;
        }

        /// v0.6.11: the attempts a task has used beside those it may have now - "3/4", and "19/6" after the limit was
        /// lowered: the count is never cut down to the limit. A usage limit spends none, so it has no limit beside it.
        private static string Attempts(Dictionary<string, object> row)
        {
            string used = ((int)Number(row, "recovery_attempts")).ToString(CultureInfo.CurrentCulture);
            object limit = Get(row, "attempt_limit");
            return limit is double ? used + "/" + ((int)(double)limit).ToString(CultureInfo.CurrentCulture) : used;
        }

        // What a filled list is made of, per list: every row's cells and the three things a row is
        // drawn from besides its text - its state's colour, its overlays and its Auto-resume switch.
        // The snapshot arrives every five seconds whether or not anything moved, and filling used to
        // rewrite every cell, invalidate the list and re-measure every cell of up to 200 rows in both
        // lists, on the window's own thread, for rows that were byte for byte the ones already there.
        private readonly Dictionary<ListView, string> filled = new Dictionary<ListView, string>();

        // How many times a list has actually been filled, and a gate list actually rebuilt. Diagnostic
        // only - nothing reads them but tests/test_gui_v069_idle.py, which is how "an unchanged snapshot
        // costs nothing" is held to being true rather than remembered.
        internal static int ListFills;

        private string ListSignature(List<Dictionary<string, object>> fresh, bool pending)
        {
            var parts = new List<string>();
            foreach (var row in fresh)
            {
                parts.Add(ListRowId(row) ?? "");
                foreach (string cell in Cells(row, pending)) parts.Add(cell ?? "");
                parts.Add(ToneFor(row).ToArgb().ToString(CultureInfo.InvariantCulture));
                parts.Add(ThreadOn(row) ? "1" : "0");
                // v0.6.16-beta.3: whether it has words for this time, which its menu and its note follow.
                parts.Add(HasOnceWords(row) ? "w" : "");
                // v0.6.19: what Why it is waiting reads off the chosen row's record - its last look and the usage reading a
                // person's click asked for - so a new one reaches the panel even where every cell stayed the same.
                parts.Add(Number(row, "gates_at").ToString("R", CultureInfo.InvariantCulture));
                var check = Map(row, "usage_check");
                parts.Add(check == null ? "" : Number(check, "at").ToString("R", CultureInfo.InvariantCulture) + Str(check, "read") +
                                               Str(check, "source"));
            }
            return string.Join("\u001f", parts.ToArray());
        }

        private void FillList(ListView list, List<object> rows, bool pending)
        {
            AllRows(list);
            var fresh = new List<Dictionary<string, object>>();
            if (rows != null)
                foreach (object entry in rows)
                {
                    var row = entry as Dictionary<string, object>;
                    if (row != null) fresh.Add(row);
                }
            // v0.6.19: the advanced edition's own rows, after the recoveries (Pending is one list).
            ListRowsJoined(list, fresh);
            // v0.6.27-beta.8 (Discussion #76): History is one timeline, sorted and filtered as the person chose (HistoryTimeline).
            if (list == historyList) fresh = HistoryTimeline(fresh);

            string signature = ListSignature(fresh, pending);
            string before;
            // A glide is mid-flight: the switch it draws is not in the records, so let the fill run.
            if (filled.TryGetValue(list, out before) && before == signature &&
                list.Items.Count == fresh.Count && resumeGlides.Count == 0)
                return;
            filled[list] = signature;
            ListFills++;

            filling = true;
            try
            {
                // The same records in the same order: only the cells that changed are
                // rewritten, so the scroll position, the focus and the selection stay where
                // the person left them. Rebuilding every five seconds sent a long history back
                // to the top and a keyboard user back to its first row.
                bool same = list.Items.Count == fresh.Count;
                for (int i = 0; same && i < fresh.Count; i++)
                    same = ListRowId(list.Items[i].Tag as Dictionary<string, object>) == ListRowId(fresh[i]);
                if (same)
                {
                    for (int i = 0; i < fresh.Count; i++)
                    {
                        ListViewItem item = list.Items[i];
                        item.Tag = fresh[i];
                        string[] cells = Cells(fresh[i], pending);
                        for (int c = 0; c < cells.Length; c++)
                            if (cells[c] != null && item.SubItems[c].Text != cells[c]) item.SubItems[c].Text = cells[c];
                    }
                    // A row is drawn from its record as well as its text - the state chip's
                    // colour, the Auto-resume box - so a record that changed repaints.
                    list.Invalidate();
                }
                else
                {
                    var chosen = Selected(list);
                    string selectedId = chosen == null ? null : ListRowId(chosen);
                    string focusedId = list.FocusedItem == null ? null
                                     : ListRowId(list.FocusedItem.Tag as Dictionary<string, object>);
                    string topId = list.TopItem == null ? null
                                 : ListRowId(list.TopItem.Tag as Dictionary<string, object>);
                    ListViewItem top = null;
                    list.BeginUpdate();
                    list.Items.Clear();
                    foreach (var row in fresh)
                    {
                        string[] cells = Cells(row, pending);
                        var item = new ListViewItem(cells[0]);
                        for (int c = 1; c < cells.Length; c++) item.SubItems.Add(cells[c] ?? "");
                        item.Tag = row;
                        list.Items.Add(item);
                        string id = ListRowId(row);
                        // Kept only while that record is still here. When the chosen record has
                        // left the list nothing is selected: an action must never move onto a
                        // conversation the person did not choose.
                        if (id != null && id == selectedId) item.Selected = true;
                        if (id != null && id == focusedId) item.Focused = true;
                        if (id != null && id == topId) top = item;
                    }
                    list.EndUpdate();
                    if (top != null)
                    {
                        try { list.TopItem = top; }
                        catch (Exception) { }
                    }
                }
                Preselect(list);
                MeasureCells(list);
                if (list == pendingList) FollowResumeSwitches();
            }
            finally
            {
                filling = false;
            }
        }

        private void Preselect(ListView list)
        {
            // The first time a list has rows its first row starts selected, so the actions
            // under it say what they would do instead of sitting greyed out. Only that once:
            // after that the selection is the person's, including having none. Selecting sends
            // nothing, and every action still asks, naming the conversation it acts on.
            if (preselected.ContainsKey(list) || list.Items.Count == 0) return;
            preselected[list] = true;
            if (list.SelectedItems.Count == 0)
            {
                list.Items[0].Selected = true;
                list.Items[0].Focused = true;
            }
        }

        /// A line's new words, with its parent laid out only when they need other room than the old ones (v0.6.14):
        /// the Overview's countdown changes every second, and the card, the grid and the page around it were laid out
        /// - every line of all four cards measured - each time, for the same bounds. Its preferred size is asked both
        /// ways a table asks, unconstrained and at its own width, before and after; any difference lays out as before.
        private static void Steady(Label label, string text)
        {
            text = text ?? "";
            if (label.Text == text) return;
            Control parent = label.Parent;
            if (parent == null || !label.AutoSize || label.Width <= 0) { label.Text = text; return; }
            Size free = label.GetPreferredSize(Size.Empty), held = label.GetPreferredSize(new Size(label.Width, 0));
            parent.SuspendLayout();
            label.Text = text;
            parent.ResumeLayout(false);
            if (label.GetPreferredSize(Size.Empty) != free || label.GetPreferredSize(new Size(label.Width, 0)) != held)
                parent.PerformLayout(label, "Text");
        }

        private void UpdateCountdowns()
        {
            // The day's scene follows the date, and starts again within a second of Reduce motion turned off (Sync).
            FollowDayScene();
            dayScene.Sync();
            if (snapshot == null) return;
            double now = Now();
            var status = Map(snapshot, "status");
            bool unreadable = snapshot.ContainsKey("pending_error");
            var pending = unreadable ? null : Items(snapshot, "pending");
            // The one place a snapshot decides the header - its light, its word and the facts under it (Hero;
            // ApplyStatus leaves it alone once there is one) - and every second, so a task that has just come due
            // shows the watcher checking. A status read since the snapshot is newer and decides it alone until the
            // next one (ApplyStatus). Before an unreadable list returns, which leaves Hero the status alone.
            if (heroStatus != null) Hero(heroStatus, null, now);
            else Hero(status, pending, now);
            TellTaskbar(status, pending, now);
            // The Overview's three lines, only while the Overview is the page in front (v0.6.14), as Pending's
            // countdowns below are; ShowPage writes them before it shows the Overview again. Each is an AutoSize label
            // on an AutoSize card, so a new countdown every second laid out the card, the grid and the hidden page
            // around them, measuring every line of all four cards, for nobody.
            bool overview = waitingLine != null && currentPage == "overview";
            if (unreadable)
            {
                if (overview)
                {
                    waitingLine.Text = UnreadableReason(status);
                    nextLine.Text = "";
                    runningLine.Text = "";
                }
                return;
            }
            double[] counts = PendingCounts(pending);
            int waiting = (int)counts[0], running = (int)counts[1];
            double next = counts[2];
            bool enabled = Equals(Get(status, "enabled"), true);
            if (overview)
            {
                waitingLine.Text = waiting == 0 && running == 0 ? S("overview.none_waiting", "Nothing is waiting to be recovered")
                                 : S("overview.waiting_count", "{n} waiting", "n", waiting);
                Steady(nextLine, !(waiting > 0 && enabled && next > 0) ? ""
                    : next <= now ? S("overview.due", "Due to be checked now")
                    : S("overview.next", "Next check in {time}", "time", Countdown(next - now)));
                runningLine.Text = running > 0 ? S("overview.running_count", "{n} running in Codex", "n", running) : "";
            }
            // Every second, and only where a person can see it: writing a sub-item is a message to the
            // native list, and a countdown changes every tick, so a hidden Pending page was sending one
            // per waiting row per second for nobody. ShowPage writes them once when it comes back.
            if (pendingList == null || currentPage != "pending") return;
            WriteCountdowns(now);
        }

        /// The Overview's counts from a pending list: {waiting, in Codex, the soonest time a waiting one is looked at, or
        /// 0}. Waiting by its code (WaitingCode), not by having a time: a task held for a person (v0.6.11) has none,
        /// since no time sends it, and is still waiting - never "running in Codex".
        internal static double[] PendingCounts(List<object> pending)
        {
            double waiting = 0, running = 0, next = 0;
            if (pending != null)
                foreach (object entry in pending)
                {
                    var row = entry as Dictionary<string, object>;
                    if (row == null) continue;
                    if (!WaitingCode(Str(row, "code")))
                    {
                        running++;
                        continue;
                    }
                    waiting++;
                    double eligible = Number(row, "eligible_at");
                    if (eligible > 0 && (next == 0 || eligible < next)) next = eligible;
                }
            return new[] { waiting, running, next };
        }

        /// Each waiting row's Next check, written only where it differs from what the row already shows.
        private void WriteCountdowns(double now)
        {
            if (pendingList == null) return;
            foreach (ListViewItem item in pendingList.Items)
            {
                // v0.6.19: a row of the edition's own keeps the time its own cell was written with (ListRowsJoined).
                if (EditionRow(item.Tag as Dictionary<string, object>)) continue;
                string text = CountdownText(item.Tag as Dictionary<string, object>, now);
                if (item.SubItems[CountdownColumn].Text != text) item.SubItems[CountdownColumn].Text = text;
            }
        }

        /// What a waiting row's Next check says at `now`: how long until it is checked, that it is due, or nothing for a
        /// row that is not waiting.
        private string CountdownText(Dictionary<string, object> row, double now)
        {
            double eligible = Number(row, "eligible_at");
            return eligible <= 0 ? "" : eligible <= now ? S("pending.due", "due now") : Countdown(eligible - now);
        }

        private static Dictionary<string, object> Selected(ListView list)
        {
            AllRows(list);
            if (list == null || list.SelectedItems.Count == 0) return null;
            return list.SelectedItems[0].Tag as Dictionary<string, object>;
        }

        /// v0.6.23 (idlefix2): every row of `list` there, when some are held aside while it is made ready (SoftList.HoldRows).
        private static void AllRows(ListView list)
        {
            var soft = list as SoftList;
            if (soft != null && soft.HoldsRows) soft.PutBackRows();
        }

        // The note says what the last Retry now did, and it says it without naming the
        // conversation - so it is shown only while that record is the chosen one. The
        // selection can move between the click and the reply, and a sentence about one
        // conversation read under another is a sentence about the other one.
        private void ShowPendingNote()
        {
            if (pendingNote == null) return;
            var chosen = Selected(pendingList);
            bool mine = pendingNoteFor == BulkNote || (pendingNoteFor != null && chosen != null &&
                        Str(chosen, "interruption_id") == pendingNoteFor);
            // v0.6.19 (the maintainer's decision of 2026-10-24): what the watcher read at a Retry now or a Rescan is said in Why it
            // is waiting (WithUsage), the one place on Pending for the usage readings; this note says what a click just did.
            string own = mine ? pendingNoteText ?? "" : "";
            // v0.6.19 (the maintainer's decision of 2026-10-24): a Rescan's note goes on to say what its click did about Codex's
            // usage - and, once the watcher has read it, what it read.
            if (mine && pendingNoteFor == BulkNote && rescanNoteText != null && ReferenceEquals(pendingNoteText, rescanNoteText))
            {
                string usage = RescanReadText(rescanAskedAt - 5) ?? rescanUsageNote;
                if (!string.IsNullOrEmpty(usage)) own = own.Length == 0 ? usage : own + " " + usage;
            }
            SetNote(pendingNote, own);
        }

        /// Why usage was not read at a person's Retry now (store/schedule.py NOT_CHECKED, the click's or the watcher's).
        internal string NotCheckedText(string why)
        {
            // An if for each, not a string switch: the in-box compiler builds a switch of six strings on a class it names at
            // random, and the window is reproducible (build/normalize_pe.py refuses it).
            if (why == "paused") return S("retry.not_checked.paused", "Usage was not checked because recovery was paused. It waits for the reset Codex gave.");
            if (why == "conversation_off") return S("retry.not_checked.conversation_off", "Usage was not checked because recovery was off for this conversation. It waits for the reset Codex gave.");
            if (why == "observe_only") return S("retry.not_checked.observe_only", "Usage was not checked because Observe only was on. It waits for the reset Codex gave.");
            if (why == "quiet_hours") return S("retry.not_checked.quiet_hours", "Usage was not checked because it was quiet hours. It waits for the reset Codex gave.");
            if (why == "offline") return S("retry.not_checked.offline", "Usage was not checked because Windows reported no internet. It waits for the reset Codex gave.");
            if (why == "busy") return S("retry.not_checked.busy", "Usage was not checked because the watcher was busy for too long. Press Retry now to ask again.");
            return S("retry.not_checked.held", "Usage was not checked because something else held the recovery. It waits for the reset Codex gave.");
        }

        /// What a usage reading a person's Retry now asked for said (the row's `usage_check`), in words, or null.
        internal string UsageCheckText(Dictionary<string, object> check)
        {
            if (check == null || !(Get(check, "at") is double)) return null;
            string time = ClockTime(Number(check, "at"));
            string read = Str(check, "read");
            if (read == "not_checked") return NotCheckedText(Str(check, "why"));
            if (read == "available")
                return !Equals(Get(check, "lifted"), true)
                    ? S("retry.checked_available_waiting", "Usage checked at {time}: available, but the recovery was no longer waiting for its reset.", "time", time)
                    : Equals(Get(check, "continued"), true)
                    ? S("retry.checked_available", "Usage checked at {time}: available. The recovery went on through every check.", "time", time)
                    : S("retry.checked_lifted_waiting", "Usage checked at {time}: available. The reset was lifted; the recovery waits for its other checks.", "time", time);
            if (read == "still_limited")
                return S("retry.checked_limited", "Usage checked at {time}: still limited. It waits for the reset Codex gave.", "time", time);
            return S("retry.checked_unknown", "Usage checked at {time}: it could not be told. Nothing changed; it waits for the reset Codex gave.", "time", time);
        }

        /// Whether Retry now is worth offering for this record.
        ///
        /// Lifted out of the button handler so something can drive it: this is a decision
        /// about a record, and a decision that only exists inside a method that reads a
        /// ListView control is a decision nothing can check. It is not the authority - the
        /// engine re-evaluates everything when the request arrives, and refuses there too -
        /// but a button that is certain to be refused is not an action, and one that is
        /// missing where it would have worked is a person concluding the product is stuck.
        internal static bool CanRetryNow(Dictionary<string, object> row, bool idle, double now)
        {
            if (row == null || !idle) return false;
            string code = Str(row, "code");
            bool waiting = code == "waiting_reset" || code == "waiting_usage" || code == "waiting_thread" ||
                           code == "scheduled" || code == "failed_retryable";
            if (!waiting) return false;
            if (Equals(Get(row, "cancel_requested"), true)) return false;
            // Retry now brings the check forward. It never moves past a pause or a conversation that is switched off;
            // where it could do none of that it is not offered. A reset that has passed, or one that is unknown, is
            // exactly where it helps - and from v0.6.19 (issue #50) so is a usage limit's reset still ahead: the click
            // asks the watcher to read usage once (control/actions.py request_retry_now), which is how a limit that
            // lifted early goes on. A reset ahead of anything else it cannot move, and it is not offered there.
            if (Number(row, "reset_at") > now && Str(row, "category") != "usage_limit") return false;
            if (HasOverlay(row, "paused") || HasOverlay(row, "thread_disabled")) return false;
            // v0.6.11: nor past a hold. A held task waits for a person to let it continue, and a check
            // brought forward would only find it held again.
            if (HasOverlay(row, "held")) return false;
            // Nor past a postponement or an objection window still ahead, which it never shortens: each
            // only ever holds a task back (store.request_retry_now).
            if (Number(row, "not_before") > now) return false;
            return true;
        }

        /// Whether a task can be postponed (v0.6.11): it is waiting, and nobody cancelled it. A pause or a
        /// conversation switched off do not stop it: postponing only ever holds a task back further.
        internal static bool CanPostpone(Dictionary<string, object> row, bool idle)
        {
            if (row == null || !idle) return false;
            string code = Str(row, "code");
            bool waiting = code == "waiting_reset" || code == "waiting_usage" || code == "waiting_thread" ||
                           code == "scheduled" || code == "failed_retryable";
            return waiting && !Equals(Get(row, "cancel_requested"), true);
        }

        /// Whether a held task can be let continue (v0.6.11): it is held, not finished and not cancelled.
        internal static bool CanRelease(Dictionary<string, object> row, bool idle)
        {
            if (row == null || !idle) return false;
            if (string.IsNullOrEmpty(Str(row, "hold"))) return false;
            return !Equals(Get(row, "terminal"), true) && !Equals(Get(row, "cancel_requested"), true);
        }

        /// Whether giving this record its attempts back could succeed. The store allows it a
        /// limited number of times; past that the button would always be refused.
        internal static bool CanGiveAttemptsBack(Dictionary<string, object> row, bool idle)
        {
            if (row == null || !idle) return false;
            if (Str(row, "code") != "exhausted") return false;
            if (Equals(Get(row, "cancel_requested"), true)) return false;
            return Number(row, "budget_resets_left") > 0;
        }

        private void UpdatePendingButtons()
        {
            if (pendingList == null) return;
            var row = Selected(pendingList);
            bool idle = busy == 0;
            bool cancelled = Equals(Get(row, "cancel_requested"), true);
            // v0.6.11: Show me what happens' made-up task is shown, and nothing is offered on it.
            bool real = row != null && !IsDemo(row);
            // v0.6.19 (the maintainer's decision of 2026-10-24): a row of the edition's own is offered its own buttons
            // (PendingButtonsUpdated) and none of a recovery's, which are hidden for it rather than greyed - decided by the
            // buttons' own bit, so nothing is laid out again while it stays as it was (Soft.OwnVisible).
            bool recovery = !EditionRow(row);
            foreach (Button button in new[] { retryButton, cancelButton, timelineButton, threadButton })
                if (Soft.OwnVisible(button) != recovery) button.Visible = recovery;
            retryButton.Enabled = real && recovery && CanRetryNow(row, idle, Now());
            cancelButton.Enabled = idle && real && recovery && !cancelled;
            timelineButton.Enabled = idle && real && recovery;
            threadButton.Enabled = idle && real && recovery;
            string off = S("action.thread_off", "Turn off for this conversation");
            string on = S("action.thread_on", "Turn on for this conversation");
            string text = ThreadOn(row) ? off : on;
            if (threadButton.Text != text) threadButton.Text = text;
            HoldWidest(threadButton, off, on);
            if (cancelAllButton != null) cancelAllButton.Enabled = idle && RecoveryRows(pendingList) > 0;
            if (rescanButton != null) rescanButton.Enabled = idle && RecoveryRows(pendingList) > 0;
            PendingButtonsUpdated(row, idle);
        }

        /// `button` as wide as the widest of `texts`, the words it says at one time or another (Turn off and Turn on for
        /// this conversation): what follows it never moves when its words change, and no room is left as a gap beside it.
        /// Up to v0.6.19-beta.3 the room for the longer words stood after the button while the shorter were shown - in
        /// Korean "이 대화 다시 켜기" is the longer, and the maintainer saw the gap before Cancel all (2026-10-25).
        private void HoldWidest(Button button, params string[] texts)
        {
            if (button == null) return;
            int widest = 0;
            foreach (string text in texts) widest = Math.Max(widest, NaturalWidth(button, text));
            if (button.MinimumSize.Width != widest) button.MinimumSize = new Size(widest, button.MinimumSize.Height);
        }

        /// How wide `button` stands saying `text`, with nothing held: measured on a button of its font and padding that is
        /// never shown, so a width already held is never measured into the next.
        private int NaturalWidth(Button button, string text)
        {
            if (widthScratch == null)
            {
                widthScratch = new SoftButton(false);
                widthScratch.AutoSize = true;
                widthScratch.AutoSizeMode = AutoSizeMode.GrowAndShrink;
            }
            widthScratch.Font = button.Font;
            widthScratch.Padding = button.Padding;
            widthScratch.MinimumSize = new Size(Px(ButtonLeast), 0);
            widthScratch.Text = text ?? button.Text;
            return widthScratch.GetPreferredSize(Size.Empty).Width;
        }

        private SoftButton widthScratch;

        private void UpdateHistoryButtons()
        {
            if (historyList == null) return;
            var row = Selected(historyList);
            bool idle = busy == 0;
            bool demo = IsDemo(row);
            if (demo) row = null;
            // v0.6.19: a delivered message is a row of the edition's own - none of a recovery's buttons is offered on it.
            bool recovery = !EditionRow(row);
            foreach (Button button in new[] { historyTimeline, historyReset })
                if (Soft.OwnVisible(button) != recovery) button.Visible = recovery;
            if (!recovery) row = null;
            historyTimeline.Enabled = idle && row != null;
            bool exhausted = Str(row, "code") == "exhausted" && !Equals(Get(row, "cancel_requested"), true);
            bool resetsLeft = Number(row, "budget_resets_left") > 0;
            historyReset.Enabled = CanGiveAttemptsBack(row, idle);
            SetNote(historyNote, demo ? S("demo.finished", "Demo finished; nothing was sent.")
                : exhausted && !resetsLeft
                ? S("history.reset_limit", "Its attempts were already given back as many times as allowed; continue this task in Codex yourself.")
                : "");
            bool off = row != null && !ThreadOn(row);
            // Decided by the button's own bit (Soft.OwnVisible), never by `Visible`: while History is
            // not the page on screen `Visible` answers false whatever the button was told, so a write
            // skipped for that left it offered beside a row whose conversation is on - and a write made
            // every time laid out the button row on every snapshot (v0.6.14).
            if (Soft.OwnVisible(historyThread) != off) historyThread.Visible = off;
            historyThread.Enabled = idle && off;
            // v0.6.27-beta.8 (Discussion #76): every recovery History has, not only those its filters show.
            historyClear.Enabled = idle && HistoryRecoveries() > 0;
            HistoryButtonsUpdated(recovery ? null : Selected(historyList), idle);
        }

        private void UpdateToggle()
        {
            if (toggleButton == null) return;
            toggleButton.Enabled = busy == 0;
            string text = shownEnabled == false ? S("action.resume", "Resume recovery") : S("action.pause", "Pause recovery");
            if (toggleButton.Text != text) toggleButton.Text = text;
        }

        /// The window's wait cursor on or off as `waited` says; off, the cursor given back at once wherever the pointer rests
        /// (ChromeHost.PointerBack): Windows asks for one only as the pointer moves (v0.6.24 final, live re-check 4, M3;
        /// v0.6.26, audit G4: every wait of the window ends so, not only the editor's).
        internal void GivePointerBack(bool waited)
        {
            UseWaitCursor = waited;
            if (!waited) ChromeHost.PointerBack();
        }

        // ---------------------------------------------------------------- actions
        private void SetBusy(bool on)
        {
            busy = Math.Max(0, busy + (on ? 1 : -1));
            // While an action is in flight every other action waits its turn, visibly. A second
            // click on a button whose first click has not been answered yet is how a person
            // ends up acting twice, or on the row that happened to be selected by then.
            //
            // v0.6.23: most calls are answered in 17 to 87 ms, and every button in the window flashed flat and back for each
            // one, the wait cursor with them. The buttons are refused at once, as ever; they and the cursor look it only when
            // the call is still running at BusyHold's end. Reduce motion: at once, as everything is there.
            // v0.6.26 (audit G4): ended, the pointer given back where it rests, never the hourglass until it moves.
            if (busy == 0) { if (UseWaitCursor) GivePointerBack(false); }
            else if (!BusyHold.Begin(delegate { UseWaitCursor = busy > 0; })) UseWaitCursor = true;
            UpdatePendingButtons();
            UpdateHistoryButtons();
            UpdateToggle();
            if (exportButton != null) exportButton.Enabled = busy == 0;
            if (repairButton != null) repairButton.Enabled = busy == 0;
            if (updateButton != null) updateButton.Enabled = busy == 0 && !updatesManaged;
            if (versionsButton != null) versionsButton.Enabled = busy == 0 && !updatesManaged;
            UpdateWatcherButton();
            if (demoButton != null) demoButton.Enabled = busy == 0;
            if (compatButton != null) compatButton.Enabled = busy == 0;
            if (saveButton != null) saveButton.Enabled = busy == 0;
            if (restoreButton != null) restoreButton.Enabled = busy == 0;
            // v0.6.12: and the header's Start watcher, which was live through every action. An install that has stopped
            // the watcher - Install another version... converting the state for an older one - would otherwise offer to
            // start the current watcher, which migrates the state back, before the installer has run.
            if (startButton != null) startButton.Enabled = busy == 0 && !starting;
            if (powerSwitch != null) powerSwitch.Enabled = busy == 0 && powerCanSwitch;
            if (busy == 0) BusyHold.End();
            // v0.6.20: the header's light follows at once, both ways (Hero, BusyLight), not at the next second's tick.
            UpdateCountdowns();
        }

        /// CallAsync's last argument for a read that only fills a card as it is shown (CardRead).
        private const bool CardRead = true;

        /// A card's read started or answered (CallAsync's CardRead, v0.6.24): the header's light shows it at once, both
        /// ways, as it shows an action (Hero, BusyLight); no button changes.
        private void SetCardRead(bool on)
        {
            cardReads = Math.Max(0, cardReads + (on ? 1 : -1));
            UpdateCountdowns();
        }

        /// Runs one bridge command on a worker and hands its reply back on this thread.
        /// Confirmation and file dialogs stay on this thread, before the call starts.
        ///
        /// v0.6.24 (the v0.6.23 final's live acceptance, I2: Settings' Restore defaults and Save greyed for one frame and
        /// plain again, 12.6 s after a window opened on Settings). `cardRead`: a read that asks only what a card shows as it
        /// is shown - what Windows offers the power action's card (LoadPower), the Codex home the homes' card suggests
        /// (LoadHomeSuggestion) - is no action in flight (SetBusy). Counted as one, it turned every button in the window off
        /// as General or Advanced showed - Save and Restore defaults with them, which could act all along - and on again at
        /// its answer, greyed once it outlasted BusyHold's moment. Its own card refuses what it cannot do meanwhile (the
        /// power switch: PowerSwitched); every other button stays as it is, and the bridge answers its calls in turn. The
        /// header's light shows it working as it shows an action (SetCardRead): a read in flight is work.
        private void CallAsync(string command, string argument, Action<Dictionary<string, object>> done, bool cardRead = false)
        {
            if (cardRead) SetCardRead(true);
            else SetBusy(true);
            System.Threading.ThreadPool.QueueUserWorkItem(delegate
            {
                Dictionary<string, object> reply;
                try { reply = bridge.Call(command, argument); }
                catch (Exception error) { reply = Failure(error); }
                MethodInvoker finish = delegate
                {
                    if (cardRead) SetCardRead(false);
                    else SetBusy(false);
                    done(reply);
                };
                try { if (IsHandleCreated && !IsDisposed) BeginInvoke(finish); }
                catch (Exception) { }
            });
        }

        // ------------------------------------------------------------ History as one timeline
        // v0.6.27-beta.8 (Discussion #76, @cervinho; the maintainer 2026-12-14 "0.6.27 beta.8에 같이 넣자"; seat hist76):
        // History is one timeline. The recoveries and the rows the advanced edition joins to them (its delivered messages and
        // its steers, ListRowsJoined) stand in one order - newest first by when each happened (Detected: a recovery's
        // detection, a message's due time, a steer's asking), the page's order before, where the edition's rows used to sit
        // under every recovery whatever their times. A click on a column's heading sorts by that column, again reverses it,
        // and the choice is kept while the Dashboard is open. The filter row over the list narrows it by conversation, kind,
        // outcome and how long ago; Clear filters shows every row again. Show me what happens' made-up row stays first and is
        // never filtered out. Clear history, Rescan and the empty line act on every row, filtered or not.
        // The joined rows carry their two times as a recovery does (detected_at, outcome_at; AdvancedSchedule.cs), so an
        // older or a Python core, which sends the rows it always sent, is sorted and filtered the same way.

        /// History's Detected and Finished columns: the two that hold times.
        private const int HistoryDetectedColumn = 3, HistoryFinishedColumn = 4;
        /// The column History is sorted by and whether downwards (newest first, Z to A); kept while the window is open.
        private int historySortColumn = HistoryDetectedColumn;
        private bool historySortDown = true;
        /// Whether the person has clicked a heading yet. Until then History keeps the core's order of its recoveries (newest
        /// detected first) and stands each of the edition's rows among them by its time (MergeTimeline); after, every row is
        /// sorted (TimelineOrder).
        private bool historySortChosen;
        /// The filter row's four drop-downs and its Clear filters button (BuildHistoryFilters).
        private SoftCombo historyByConversation, historyByKind, historyByOutcome, historyByDate;
        private Button historyFiltersClear;
        /// Every row History has, after the edition's are joined and before the filters: what Clear history counts.
        private List<Dictionary<string, object>> historyAll = new List<Dictionary<string, object>>();
        /// Set while the drop-downs' choices are written, so writing them filters nothing.
        private bool historyChoosing;
        /// The choices each drop-down was last given (value and words, one string), so unchanged choices are not written.
        private readonly Dictionary<ComboBox, string> historyChoicesShown = new Dictionary<ComboBox, string>();

        // v0.6.27 (the maintainer 2026-12-15, "사용자가 지정한 값도 가능했으면 좋겠어" and then "사용자 지정을 할 수 있는 팝업이 뜨게 해";
        // seat histrange): the date filter also takes a period of the person's own. Its last choice, Custom..., opens a small
        // dialog (BuildHistoryPeriod) with two lines to choose between - Last, a number of hours or days back from now, and
        // Date range, a first and a last calendar day, both inclusive, on this PC's clock. The period applied is one more
        // choice before Custom..., said in words, and there only while it is the one chosen. Like every filter it holds no
        // setting: the dialog starts on what is applied, else on its defaults (Last 3 days; the last 7 days ending today).
        /// The date drop-down's choice for the period applied, and Custom..., which is never a filter.
        private const string HistoryPeriodChoice = "period", HistoryCustomChoice = "custom";
        /// Last's number: from 1 to this, its default, and its units.
        private const int HistoryLastMost = 999, HistoryLastDefault = 3;
        private const string HistoryUnitHours = "h", HistoryUnitDays = "d";
        /// Date range's default: this many days ending today, today counted.
        private const int HistoryRangeDefaultDays = 7;
        /// How far back the day drop-downs reach at least, and at most, in days before today (HistoryDayChoices).
        private const int HistoryDaysAtLeast = 30, HistoryDaysAtMost = 3660;

        /// A period of the person's own: Date range's two days where Range, else Last's number and unit.
        private sealed class HistoryPeriod
        {
            internal bool Range;
            internal int Count;
            internal string Unit;
            internal DateTime First, Last;
        }

        /// The period applied (null: none), and the one the dialog was closed with Apply on (null: it was cancelled).
        private HistoryPeriod historyPeriod, historyPeriodTaken;
        /// The date filter in force: the last choice that was one. Custom... never is, so the list stays as it was while the
        /// dialog is open.
        private string historyDateHeld = "";
        /// Whether End or Page Down was the last key the closed date drop-down took (HistoryDateAsks).
        private bool historyDateToEnd;

        /// The filter row over History's list: conversation, kind, outcome and how long ago, then Clear filters - each
        /// drop-down's first choice is "all", and its name is the column it filters.
        private Control BuildHistoryFilters()
        {
            var top = new SoftFlow();
            top.Dock = DockStyle.Top;
            top.AutoSize = true;
            top.AutoSizeMode = AutoSizeMode.GrowAndShrink;
            top.WrapContents = true;
            top.Padding = Pad(0, 0, 0, 12);
            historyByConversation = HistoryFilter(S("pending.col_conversation", "Conversation"), 200);
            historyByKind = HistoryFilter(S("pending.col_category", "Kind"), 160);
            historyByOutcome = HistoryFilter(S("history.col_outcome", "Outcome"), 160);
            historyByDate = HistoryFilter(S("history.col_detected", "Detected"), 150);
            historyByDate.Items.Add(new Choice("", S("stats.all", "All time")));
            historyByDate.Items.Add(new Choice("1", S("history.filter.day", "Last 24 hours")));
            historyByDate.Items.Add(new Choice("7", S("stats.days7", "Last 7 days")));
            historyByDate.Items.Add(new Choice("30", S("stats.days30", "Last 30 days")));
            historyByDate.Items.Add(new Choice(HistoryCustomChoice, S("history.filter.custom", "Custom...")));
            historyByDate.Width = Math.Max(Px(150), Math.Max(WidestChoice(historyByDate), WidestHistoryPeriod()));
            historyByDate.KeyDown += delegate(object sender, KeyEventArgs e)
            {
                historyDateToEnd = e.KeyCode == Keys.End || e.KeyCode == Keys.PageDown;
            };
            historyPeriod = null;
            historyDateHeld = "";
            // Chosen as it is made, not a change of the person's: History is filled where its page is, not while it is built.
            historyChoosing = true;
            try { historyByDate.SelectedIndex = 0; }
            finally { historyChoosing = false; }
            HistoryChoices(historyByConversation, S("history.filter.all_conversations", "All conversations"), null);
            HistoryChoices(historyByKind, S("history.filter.all_kinds", "All kinds"), null);
            HistoryChoices(historyByOutcome, S("history.filter.all_outcomes", "All outcomes"), null);
            historyFiltersClear = MakeButton(S("history.filter.clear", "Clear filters"), false, delegate { ClearHistoryFilters(); });
            historyFiltersClear.Margin = new Padding(0);
            historyFiltersClear.Enabled = false;
            foreach (Control control in new Control[] { historyByConversation, historyByKind, historyByOutcome, historyByDate,
                                                        historyFiltersClear })
                top.Controls.Add(control);
            return top;
        }

        /// How wide `combo` must be to show its widest choice whole, at this window's font and scaling.
        private int WidestChoice(ComboBox combo)
        {
            int widest = 0;
            foreach (object item in combo.Items)
                widest = Math.Max(widest, TextRenderer.MeasureText(item.ToString(), Font).Width);
            return WithChoiceRoom(widest);
        }

        /// How wide a drop-down is whose words are `words` wide.
        private int WithChoiceRoom(int words)
        {
            return words + Px(Brand.SelectPadLeft + Brand.SelectPadRight + 4);
        }

        /// How wide the date drop-down must be for the widest period it can come to say - two days, or the largest number
        /// of hours or days - so it never grows under the person's eyes when one is applied.
        private int WidestHistoryPeriod()
        {
            int widest = 0;
            var period = new HistoryPeriod();
            period.Count = HistoryLastMost;
            period.First = new DateTime(2000, 12, 28);
            period.Last = new DateTime(2000, 12, 29);
            foreach (string unit in new[] { HistoryUnitHours, HistoryUnitDays, "" })
            {
                period.Range = unit == "";
                period.Unit = unit;
                widest = Math.Max(widest, TextRenderer.MeasureText(HistoryPeriodWords(period), Font).Width);
            }
            return WithChoiceRoom(widest);
        }

        /// A period as the date drop-down says it: Last 3 days, Last 12 hours, the two days, or the one day both are.
        private string HistoryPeriodWords(HistoryPeriod period)
        {
            if (period.Range)
            {
                string first = HistoryDayValue(period.First), last = HistoryDayValue(period.Last);
                return first == last ? first : first + " – " + last;
            }
            bool hours = period.Unit == HistoryUnitHours;
            if (period.Count == 1)
                return hours ? S("history.filter.last_hours_one", "Last 1 hour") : S("history.filter.last_days_one", "Last 1 day");
            return hours ? S("history.filter.last_hours", "Last {n} hours", "n", period.Count)
                         : S("history.filter.last_days", "Last {n} days", "n", period.Count);
        }

        /// The date drop-down changed: whether nothing is to be filtered for it. Custom... taken from the open list (a click,
        /// Enter, Space or Tab on it) opens the dialog. Reached with the list closed - an arrow, End or a letter typed - it is
        /// not taken: a dialog is no answer to an arrow key, and a box that said Custom... over a list filtered otherwise
        /// would say what is not so. The choice before it stays, as at the end of any list; End and Page Down go to the last
        /// choice that filters.
        private bool HistoryDateAsks()
        {
            if (historyChoosing) return false;
            string chosen = HistoryChosen(historyByDate);
            if (chosen != HistoryCustomChoice)
            {
                historyDateHeld = chosen;
                if (chosen != HistoryPeriodChoice) DropHistoryPeriod();
                return false;
            }
            if (historyByDate.Taking)
            {
                // After the drop-down has finished taking the item, never inside its own event.
                if (IsHandleCreated) BeginInvoke((MethodInvoker)AskHistoryPeriod);
                return true;
            }
            string held = historyDateHeld;
            if (historyDateToEnd) held = ((Choice)historyByDate.Items[historyByDate.Items.Count - 2]).Value;
            bool moved = held != historyDateHeld;
            HoldHistoryDate(held);
            return !moved;
        }

        /// The date drop-down put on the choice `value`, which is in force from now on; nothing is filled.
        private void HoldHistoryDate(string value)
        {
            historyDateHeld = value;
            bool was = historyChoosing;
            historyChoosing = true;
            try
            {
                for (int i = 0; i < historyByDate.Items.Count; i++)
                    if (((Choice)historyByDate.Items[i]).Value == value && historyByDate.SelectedIndex != i)
                        historyByDate.SelectedIndex = i;
            }
            finally { historyChoosing = was; }
        }

        /// Where the date drop-down holds the period applied, or -1.
        private int HistoryPeriodAt()
        {
            for (int i = 0; historyByDate != null && i < historyByDate.Items.Count; i++)
                if (((Choice)historyByDate.Items[i]).Value == HistoryPeriodChoice) return i;
            return -1;
        }

        /// The period applied gone, and its choice with it: another choice was made, or the filters cleared.
        private void DropHistoryPeriod()
        {
            historyPeriod = null;
            int at = HistoryPeriodAt();
            if (at >= 0) historyByDate.Items.RemoveAt(at);
        }

        /// The dialog for a period of the person's own, opened over the window, and what it was closed with taken.
        private void AskHistoryPeriod()
        {
            if (auditing || historyByDate == null) return;
            historyPeriodTaken = null;
            using (Form dialog = BuildHistoryPeriod()) dialog.ShowDialog(this);
            TakeHistoryPeriod();
        }

        /// What the dialog was closed with: a period applied is the date drop-down's choice, and the list is filled; after
        /// Cancel the drop-down goes back to what was in force, and the list is left as it is. The drop-down has the
        /// keyboard again.
        private void TakeHistoryPeriod()
        {
            HistoryPeriod taken = historyPeriodTaken;
            historyPeriodTaken = null;
            if (taken != null)
            {
                historyPeriod = taken;
                var said = new Choice(HistoryPeriodChoice, HistoryPeriodWords(taken));
                int at = HistoryPeriodAt();
                historyChoosing = true;
                try
                {
                    if (at >= 0) historyByDate.Items[at] = said;
                    else historyByDate.Items.Insert(historyByDate.Items.Count - 1, said);
                }
                finally { historyChoosing = false; }
            }
            HoldHistoryDate(taken != null ? HistoryPeriodChoice : historyDateHeld);
            if (taken != null) HistoryFiltersChanged();
            if (historyByDate.CanFocus) historyByDate.Focus();
        }

        // The dialog's controls, for the tests.
        private ChoiceCard historyPeriodSpan, historyPeriodRange;
        private SoftNumber historyPeriodCount;
        private SoftCombo historyPeriodUnit, historyPeriodFirst, historyPeriodLast;
        private Label historyPeriodRefused;
        private Button historyPeriodApply, historyPeriodCancel;

        /// The dialog for a period of the person's own, built and not shown: Last with its number and unit, Date range with
        /// its two days, the line that refuses a first day after the last, and Apply and Cancel. It starts on the period
        /// applied, else on the defaults. Apply leaves the period in historyPeriodTaken and closes it.
        private Form BuildHistoryPeriod()
        {
            var dialog = new SoftDialog();
            dialog.Text = S("history.filter.period", "Custom period");
            dialog.Font = Font;
            dialog.BackColor = Canvas;
            dialog.ForeColor = Ink;
            Soft.DialogBar(dialog);
            dialog.FormBorderStyle = FormBorderStyle.FixedDialog;
            dialog.StartPosition = FormStartPosition.CenterParent;
            dialog.MinimizeBox = false;
            dialog.MaximizeBox = false;
            dialog.ShowInTaskbar = false;

            DateTime today = OnTheClock(Now()).Date;
            bool range = historyPeriod != null && historyPeriod.Range, span = historyPeriod != null && !range;
            ChoiceCard last = historyPeriodSpan = new ChoiceCard("last", S("history.filter.last", "Last"), "");
            ChoiceCard days = historyPeriodRange = new ChoiceCard("range", S("history.filter.range", "Date range"), "");
            SoftNumber count = historyPeriodCount = new SoftNumber();
            GiveTextRoom(count.Spin);
            count.Spin.DecimalPlaces = 0;
            count.Spin.Minimum = 1;
            count.Spin.Maximum = HistoryLastMost;
            count.Spin.Value = span ? historyPeriod.Count : HistoryLastDefault;
            count.Spin.AccessibleName = S("history.filter.count", "How many");
            count.AccessibleName = count.Spin.AccessibleName;
            count.Width = Px(76);
            IgnoreWheel(count.Spin);
            SoftCombo unit = historyPeriodUnit = HistoryFilter(S("own.unit", "Unit"), 110, false);
            unit.Items.Add(new Choice(HistoryUnitHours, S("own.unit.h", "hours")));
            unit.Items.Add(new Choice(HistoryUnitDays, S("history.filter.days", "days")));
            unit.Width = Math.Max(Px(110), WidestChoice(unit));
            unit.SelectedIndex = span && historyPeriod.Unit == HistoryUnitHours ? 0 : 1;
            SoftCombo first = historyPeriodFirst = HistoryFilter(S("history.filter.from", "First day"), 130, false);
            SoftCombo final = historyPeriodLast = HistoryFilter(S("history.filter.to", "Last day"), 130, false);
            HistoryDayChoices(first, today, range ? historyPeriod.First : today.AddDays(1 - HistoryRangeDefaultDays));
            HistoryDayChoices(final, today, range ? historyPeriod.Last : today);
            foreach (SoftCombo combo in new[] { first, final }) combo.Width = Math.Max(Px(130), WidestChoice(combo));
            var dash = Value("–");

            // The two choices one under the other, as wide as the wider of them, each with its inputs on its line.
            var lines = new SoftStack();
            // Measured below, before they are in the dialog whose font they would take.
            lines.Font = Font;
            lines.AutoSize = true;
            lines.AutoSizeMode = AutoSizeMode.GrowAndShrink;
            lines.ColumnCount = 2;
            lines.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
            lines.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
            lines.BackColor = Palette.Card;
            lines.Margin = new Padding(0);
            int widest = 0;
            using (Font bold = Soft.Weighted(Font, Font.SizeInPoints, 600))
                foreach (ChoiceCard card in new[] { last, days })
                    widest = Math.Max(widest, TextRenderer.MeasureText(card.Text, bold).Width);
            foreach (ChoiceCard card in new[] { last, days })
            {
                card.Font = Font;
                // The card's own room around its words (ChoiceCard.TextColumn), and a little over.
                card.Width = widest + Px(40 + 12 + 4);
                card.Height = card.HeightFor(card.Width);
                card.Margin = Pad(0, card == last ? 0 : 8, 0, 0);
                var row = new SoftFlow();
                row.AutoSize = true;
                row.AutoSizeMode = AutoSizeMode.GrowAndShrink;
                row.WrapContents = false;
                row.BackColor = Palette.Card;
                row.Margin = new Padding(Px(12), card.Margin.Top + Math.Max(0, (card.Height - SoftCombo.FieldHeight) / 2), 0, 0);
                Control[] inputs = card == last ? new Control[] { count, unit } : new Control[] { first, dash, final };
                foreach (Control input in inputs)
                {
                    input.Margin = new Padding(input == unit ? Px(8) : 0, 0, 0, 0);
                    row.Controls.Add(input);
                }
                lines.Controls.Add(card);
                lines.Controls.Add(row);
            }
            // On the fields' centre line, as the Custom... dialog's colon between its two numbers is.
            dash.Margin = new Padding(Px(6), Math.Max(0, (SoftCombo.FieldHeight - TextRenderer.MeasureText("–", Font).Height) / 2),
                                      Px(6), 0);

            // And 4 px: the dash asks for a device pixel more once it has a window, at some scalings (measured).
            int width = Math.Max(Px(440), lines.GetPreferredSize(Size.Empty).Width + Px(32 + 4));
            var body = new SoftStack();
            body.Dock = DockStyle.Fill;
            body.ColumnCount = 1;
            body.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100f));
            body.GrowStyle = TableLayoutPanelGrowStyle.AddRows;
            body.BackColor = Canvas;
            body.Controls.Add(lines);
            // The refusal's line is kept from the start, as high as its words wrap to, so nothing moves when it is said.
            string refusal = S("history.filter.range_refused", "The first day is after the last day.");
            Label refused = historyPeriodRefused = Value(refusal);
            refused.Font = Font;
            refused.ForeColor = Palette.Danger;
            refused.LiveSetting = AutomationLiveSetting.Polite;
            refused.Margin = Pad(0, 8, 0, 0);
            refused.MaximumSize = new Size(width - Px(32), 0);
            refused.MinimumSize = new Size(0, refused.GetPreferredSize(new Size(width - Px(32), 0)).Height);
            refused.Text = "";
            body.Controls.Add(refused);
            Control bodyCard = DialogBodyCard(body);
            dialog.Controls.Add(bodyCard);

            FlowLayoutPanel buttons = ButtonRow();
            buttons.FlowDirection = FlowDirection.RightToLeft;
            buttons.Padding = Pad(0, 0, 16, 16);
            Button apply = historyPeriodApply = MakeButton(S("history.filter.apply", "Apply"), true, delegate
            {
                var taken = new HistoryPeriod();
                taken.Range = days.Checked;
                taken.Count = (int)count.Spin.Value;
                taken.Unit = HistoryChosen(unit);
                if (!HistoryDayChosen(first, out taken.First) || !HistoryDayChosen(final, out taken.Last)) return;
                if (taken.Range && taken.First > taken.Last) return;
                historyPeriodTaken = taken;
                dialog.Close();
            });
            Button cancel = historyPeriodCancel = MakeButton(S("action.cancel", "Cancel"), false, delegate { dialog.Close(); });
            buttons.Controls.Add(apply);
            buttons.Controls.Add(cancel);
            dialog.Controls.Add(buttons);
            dialog.AcceptButton = apply;
            dialog.CancelButton = cancel;

            (range ? days : last).Checked = true;
            dialog.ActiveControl = range ? (Control)first : count.Spin;

            // Apply offered, and the refusal said, for the line that is chosen.
            MethodInvoker judge = delegate
            {
                DateTime from, to;
                bool no = days.Checked && HistoryDayChosen(first, out from) && HistoryDayChosen(final, out to) && from > to;
                apply.Enabled = !no;
                if ((refused.Text != "") == no) return;
                refused.Text = no ? refusal : "";
                if (!no || !refused.IsHandleCreated) return;
                try { refused.AccessibilityObject.RaiseLiveRegionChanged(); }
                catch (Exception) { }
            };
            last.CheckedChanged += delegate { judge(); };
            days.CheckedChanged += delegate { judge(); };
            // Using an input chooses its line: changing it, opening its list or clicking it. Tab only passes over it - on the
            // way to Apply it would otherwise choose the other line.
            EventHandler spans = delegate { last.Checked = true; }, ranges = delegate { days.Checked = true; judge(); };
            count.Spin.TextChanged += spans;
            count.Spin.ValueChanged += spans;
            count.Spin.MouseDown += delegate { last.Checked = true; };
            unit.DropDown += spans;
            unit.SelectedIndexChanged += spans;
            foreach (SoftCombo combo in new[] { first, final })
            {
                combo.DropDown += ranges;
                combo.SelectedIndexChanged += ranges;
            }

            int across = width + DialogCardGrowth().Width;
            dialog.ClientSize = new Size(across, bodyCard.GetPreferredSize(new Size(across, 0)).Height +
                                                 buttons.GetPreferredSize(new Size(across, 0)).Height);
            return dialog;
        }

        /// `combo`'s days: every day from the oldest row's (at least HistoryDaysAtLeast and at most HistoryDaysAtMost before
        /// `today`) to `today`, oldest first, each written yyyy-MM-dd; `chosen` chosen, kept among them where it is outside.
        private void HistoryDayChoices(SoftCombo combo, DateTime today, DateTime chosen)
        {
            DateTime from = today.AddDays(-HistoryDaysAtLeast);
            foreach (var row in historyAll)
            {
                double at = Number(row, "detected_at");
                if (at > 0 && !IsDemo(row) && OnTheClock(at).Date < from) from = OnTheClock(at).Date;
            }
            if (from < today.AddDays(-HistoryDaysAtMost)) from = today.AddDays(-HistoryDaysAtMost);
            var days = new List<DateTime>();
            if (chosen.Date < from) days.Add(chosen.Date);
            for (DateTime day = from; day <= today; day = day.AddDays(1)) days.Add(day);
            if (chosen.Date > today) days.Add(chosen.Date);
            combo.BeginUpdate();
            foreach (DateTime day in days) combo.Items.Add(new Choice(HistoryDayValue(day), HistoryDayValue(day)));
            combo.SelectedIndex = days.IndexOf(chosen.Date);
            combo.EndUpdate();
        }

        /// A day as the day drop-downs hold and show it: yyyy-MM-dd, as History's Detected and Finished columns write it.
        private static string HistoryDayValue(DateTime day)
        {
            return day.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
        }

        /// The day a day drop-down has chosen, or false where it has none.
        private static bool HistoryDayChosen(ComboBox combo, out DateTime day)
        {
            return DateTime.TryParseExact(HistoryChosen(combo), "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None,
                                          out day);
        }

        /// One of the filter row's drop-downs, `width` wide at 96 DPI, named for the column it filters - or, where it
        /// filters nothing itself (`filters` false), one of the Custom period dialog's.
        private SoftCombo HistoryFilter(string name, int width, bool filters = true)
        {
            var combo = new SoftCombo();
            combo.Width = Px(width);
            combo.Margin = new Padding(0, 0, Px(9), Px(6));
            combo.AccessibleName = name;
            IgnoreWheel(combo);
            if (filters) combo.SelectedIndexChanged += delegate
            {
                if (combo == historyByDate && HistoryDateAsks()) return;
                if (!historyChoosing) HistoryFiltersChanged();
            };
            return combo;
        }

        /// `combo`'s choices: "all" first, then `found` (value, words) in the order of their words; the chosen value kept,
        /// and kept among them while no row has it any more, so a filter never changes by itself.
        private void HistoryChoices(SoftCombo combo, string all, List<KeyValuePair<string, string>> found)
        {
            if (combo == null) return;
            var choices = new List<KeyValuePair<string, string>>(found ?? new List<KeyValuePair<string, string>>());
            Choice chosen = combo.SelectedItem as Choice;
            string keep = chosen == null ? "" : chosen.Value;
            if (keep != "" && !choices.Exists(delegate(KeyValuePair<string, string> pair) { return pair.Key == keep; }))
                choices.Add(new KeyValuePair<string, string>(keep, chosen.ToString()));
            choices.Sort(delegate(KeyValuePair<string, string> a, KeyValuePair<string, string> b)
            {
                int words = string.Compare(a.Value, b.Value, StringComparison.CurrentCultureIgnoreCase);
                return words != 0 ? words : string.CompareOrdinal(a.Key, b.Key);
            });
            var shown = new StringBuilder(all);
            foreach (var pair in choices) shown.Append('\u001f').Append(pair.Key).Append('\u001e').Append(pair.Value);
            string written;
            if (historyChoicesShown.TryGetValue(combo, out written) && written == shown.ToString()) return;
            historyChoicesShown[combo] = shown.ToString();
            historyChoosing = true;
            try
            {
                combo.BeginUpdate();
                combo.Items.Clear();
                combo.Items.Add(new Choice("", all));
                int at = 0;
                foreach (var pair in choices)
                {
                    combo.Items.Add(new Choice(pair.Key, pair.Value));
                    if (pair.Key == keep) at = combo.Items.Count - 1;
                }
                combo.SelectedIndex = at;
                combo.EndUpdate();
            }
            finally { historyChoosing = false; }
        }

        /// The value a filter drop-down has chosen: "" for all.
        private static string HistoryChosen(ComboBox combo)
        {
            var chosen = combo == null ? null : combo.SelectedItem as Choice;
            return chosen == null ? "" : chosen.Value;
        }

        /// Whether any filter narrows History.
        private bool HistoryFiltered()
        {
            return HistoryChosen(historyByConversation) != "" || HistoryChosen(historyByKind) != "" ||
                   HistoryChosen(historyByOutcome) != "" || historyDateHeld != "";
        }

        /// Every filter back to "all", and the list filled once.
        private void ClearHistoryFilters()
        {
            historyChoosing = true;
            try
            {
                foreach (ComboBox combo in new ComboBox[] { historyByConversation, historyByKind, historyByOutcome, historyByDate })
                    if (combo != null && combo.Items.Count > 0 && combo.SelectedIndex != 0) combo.SelectedIndex = 0;
                // The person's own period gone with them: Custom... opens on its defaults again.
                DropHistoryPeriod();
                historyDateHeld = "";
            }
            finally { historyChoosing = false; }
            HistoryFiltersChanged();
        }

        /// A filter or the sort changed: History filled again from the snapshot last read.
        private void HistoryFiltersChanged()
        {
            if (historyList == null || snapshot == null || Unreadable(snapshot, "history"))
            {
                if (historyFiltersClear != null) historyFiltersClear.Enabled = HistoryFiltered();
                return;
            }
            FillList(historyList, WithDemo(Items(snapshot, "history"), demoHistory, true), false);
            ShowHistoryEmpty();
            UpdateHistoryButtons();
        }

        /// A click on one of History's headings: sorted by that column - again, the other way. A time starts newest first,
        /// words from A.
        private void SortHistory(int column)
        {
            if (historyList == null || column < 0 || column >= historyList.Columns.Count) return;
            historySortChosen = true;
            if (column == historySortColumn) historySortDown = !historySortDown;
            else
            {
                historySortColumn = column;
                historySortDown = column == HistoryDetectedColumn || column == HistoryFinishedColumn;
            }
            // The headings show the arrow on the column chosen (DrawHeader).
            historyList.Invalidate(true);
            HistoryFiltersChanged();
            ShowSortedHistory();
        }

        /// v0.6.27 (the final's live check, 2026-12-15): after a sort - the first click on a heading and every click after it
        /// alike - the list shows its selected row, wherever the sort put it, and with none selected starts at its top. The
        /// fill keeps the row that was at the top, which a reversed order moves to the far end: the list stayed scrolled
        /// about eight rows down with the selected row out of view.
        private void ShowSortedHistory()
        {
            if (historyList == null || historyList.Items.Count == 0) return;
            try
            {
                historyList.EnsureVisible(historyList.SelectedIndices.Count > 0 ? historyList.SelectedIndices[0] : 0);
            }
            catch (Exception) { }
        }

        /// Whether `column` of `list` is the one History is sorted by, and which way (DrawHeader's arrow): 0 not, 1 up, 2 down.
        private int SortedHeading(ListView list, int column)
        {
            if (list == null || list != historyList || column != historySortColumn) return 0;
            return historySortDown ? 2 : 1;
        }

        /// The arrow at the end of a sorted column's heading, in the heading's ink: up for A to Z and oldest first, down for
        /// the other way. Mirrored, at the heading's left end.
        private void DrawSortArrow(Graphics graphics, Rectangle bounds, bool mirrored, int way)
        {
            int size = Px(7), half = size / 2;
            int x = mirrored ? bounds.Left + Px(4) : bounds.Right - Px(4) - size;
            int y = bounds.Top + (bounds.Height - half) / 2;
            Point[] points = way == 2
                ? new[] { new Point(x, y), new Point(x + size, y), new Point(x + half, y + half) }
                : new[] { new Point(x, y + half), new Point(x + size, y + half), new Point(x + half, y) };
            SmoothingMode was = graphics.SmoothingMode;
            graphics.SmoothingMode = SmoothingMode.AntiAlias;
            graphics.FillPolygon(Soft.Fill(Secondary), points);
            graphics.SmoothingMode = was;
        }

        /// How much of a sorted heading's end the arrow keeps (DrawHeader): the arrow and a gap before the words.
        private int SortArrowRoom { get { return Px(13); } }

        /// History's rows as one timeline: Show me what happens' made-up row first, then every other row the filters keep,
        /// in the order chosen; the filters' choices written from every row. `rows` is every row there is (historyAll).
        private List<Dictionary<string, object>> HistoryTimeline(List<Dictionary<string, object>> rows)
        {
            historyAll = rows;
            var made = new List<Dictionary<string, object>>();
            var others = new List<Dictionary<string, object>>();
            foreach (var row in rows)
                if (IsDemo(row)) made.Add(row);
                else others.Add(row);
            var cells = new List<string[]>();
            foreach (var row in others) cells.Add(Cells(row, false));
            WriteHistoryChoices(others, cells);
            string conversation = HistoryChosen(historyByConversation), kind = HistoryChosen(historyByKind),
                   outcome = HistoryChosen(historyByOutcome), since = historyDateHeld;
            double now = Now();
            // The person's own period: Last as seconds back from now, Date range as its two days on this PC's clock.
            HistoryPeriod period = since == HistoryPeriodChoice ? historyPeriod : null;
            double back = period == null ? 0 : period.Count * (period.Unit == HistoryUnitHours ? 3600.0 : 86400.0);
            var kept = new List<int>();
            for (int i = 0; i < others.Count; i++)
            {
                var row = others[i];
                if (conversation != "" && HistoryConversationKey(row, cells[i]) != conversation) continue;
                if (kind != "" && HistoryKindKey(row) != kind) continue;
                if (outcome != "" && HistoryOutcomeKey(row, cells[i]) != outcome) continue;
                double at = Number(row, "detected_at");
                if (period == null) { if (!WithinHistoryRange(at, now, since)) continue; }
                else if (!period.Range) { if (!WithinHistorySpan(at, now, back)) continue; }
                else if (!(at > 0) || !WithinHistoryDays(OnTheClock(at).Date, period.First, period.Last)) continue;
                kept.Add(i);
            }
            bool byTime = historySortColumn == HistoryDetectedColumn || historySortColumn == HistoryFinishedColumn;
            var texts = new string[kept.Count];
            var times = new double[kept.Count];
            for (int k = 0; k < kept.Count; k++)
            {
                var row = others[kept[k]];
                string[] own = cells[kept[k]];
                texts[k] = historySortColumn < own.Length ? own[historySortColumn] ?? "" : "";
                times[k] = Number(row, historySortColumn == HistoryFinishedColumn ? "outcome_at" : "detected_at");
            }
            int[] order;
            if (historySortChosen) order = TimelineOrder(texts, times, byTime, historySortDown);
            else
            {
                var edition = new bool[kept.Count];
                for (int k = 0; k < kept.Count; k++) edition[k] = EditionRow(others[kept[k]]);
                order = MergeTimeline(edition, times);
            }
            foreach (int k in order) made.Add(others[kept[k]]);
            return made;
        }

        /// History's order before a heading is clicked (indices into `edition` and `times`, each row's Detected time): the
        /// recoveries in the order the core gave them, newest detected first, and each of the edition's rows (`edition`),
        /// newest first among themselves, before the first recovery older than it - one timeline in which no recovery
        /// moves. An edition row with no time comes last.
        internal static int[] MergeTimeline(bool[] edition, double[] times)
        {
            var recoveries = new List<int>();
            var own = new List<int>();
            for (int i = 0; i < edition.Length; i++)
                if (edition[i]) own.Add(i);
                else recoveries.Add(i);
            var ownTimes = new double[own.Count];
            for (int j = 0; j < own.Count; j++) ownTimes[j] = times[own[j]];
            int[] newest = TimelineOrder(new string[own.Count], ownTimes, true, true);
            var order = new List<int>();
            int next = 0;
            foreach (int recovery in recoveries)
            {
                while (next < newest.Length && ownTimes[newest[next]] > 0 && ownTimes[newest[next]] > times[recovery])
                    order.Add(own[newest[next++]]);
                order.Add(recovery);
            }
            while (next < newest.Length) order.Add(own[newest[next++]]);
            return order.ToArray();
        }

        /// The order of History's rows (indices into `texts` and `times`): by `times` where `byTime`, else by `texts` in the
        /// reader's culture, ignoring case; `down` newest first or Z to A. A row with no time is last either way, and rows
        /// that compare equal keep the order they came in.
        internal static int[] TimelineOrder(string[] texts, double[] times, bool byTime, bool down)
        {
            int count = byTime ? times.Length : texts.Length;
            var order = new int[count];
            for (int i = 0; i < count; i++) order[i] = i;
            var sorted = new List<int>(order);
            sorted.Sort(delegate(int a, int b)
            {
                int found;
                if (byTime)
                {
                    bool noA = !(times[a] > 0), noB = !(times[b] > 0);
                    if (noA != noB) return noA ? 1 : -1;
                    found = times[a].CompareTo(times[b]);
                }
                else found = string.Compare(texts[a] ?? "", texts[b] ?? "", StringComparison.CurrentCultureIgnoreCase);
                if (down) found = -found;
                return found != 0 ? found : a.CompareTo(b);
            });
            return sorted.ToArray();
        }

        /// Whether a row that happened at `at` is inside the range a filter names ("" any time, else that many days back
        /// from `now`). A row with no time is outside every range.
        internal static bool WithinHistoryRange(double at, double now, string days)
        {
            if (string.IsNullOrEmpty(days)) return true;
            int count;
            if (!int.TryParse(days, NumberStyles.Integer, CultureInfo.InvariantCulture, out count) || count <= 0) return true;
            return at > 0 && at >= now - count * 86400.0;
        }

        /// Whether a row that happened at `at` is inside Last's span: `back` seconds back from `now`. A row with no time is
        /// outside it.
        internal static bool WithinHistorySpan(double at, double now, double back)
        {
            return at > 0 && at >= now - back;
        }

        /// Whether a row whose day (on this PC's clock) is `day` is inside Date range: from `first` to `last`, both days
        /// inclusive.
        internal static bool WithinHistoryDays(DateTime day, DateTime first, DateTime last)
        {
            return day.Date >= first.Date && day.Date <= last.Date;
        }

        /// What the conversation filter knows a row by: its conversation, and the Codex home it is of where more than one
        /// is watched.
        private static string HistoryConversationKey(Dictionary<string, object> row, string[] cells)
        {
            string thread = Str(row, "thread_id");
            if (string.IsNullOrEmpty(thread)) return "name " + (cells.Length > 0 ? cells[0] ?? "" : "");
            return "thread " + thread + "\u001f" + (Str(row, "home") ?? "");
        }

        /// What the kind filter knows a row by: a recovery's reason, or the kind of an edition's row.
        private static string HistoryKindKey(Dictionary<string, object> row)
        {
            return EditionRow(row) ? "row " + Str(row, RowKindKey) : "reason " + (Str(row, "category") ?? "");
        }

        /// The kind's words in the filter: the reason's name, without the tokens its row adds (KindLabel), or the edition
        /// row's Kind cell.
        private string HistoryKindWords(Dictionary<string, object> row, string[] cells)
        {
            if (EditionRow(row)) return cells.Length > 2 ? cells[2] ?? "" : "";
            string category = Str(row, "category") ?? "";
            return S("reason." + category, S("field.recover_" + category, category.Replace('_', ' ')));
        }

        /// What the outcome filter knows a row by: a recovery's state, or an edition row's Outcome cell.
        private static string HistoryOutcomeKey(Dictionary<string, object> row, string[] cells)
        {
            if (EditionRow(row)) return "row " + (cells.Length > 1 ? cells[1] ?? "" : "");
            return "code " + (Str(row, "code") ?? Str(row, "state") ?? "");
        }

        /// The outcome's words in the filter: the state's own name, without what CodeLabel adds of a row's overlays.
        private string HistoryOutcomeWords(Dictionary<string, object> row, string[] cells)
        {
            if (EditionRow(row)) return cells.Length > 1 ? cells[1] ?? "" : "";
            string code = Str(row, "code") ?? Str(row, "state") ?? "";
            return S("code." + code, code.Replace('_', ' '));
        }

        /// The three drop-downs' choices from every row History has (`rows`, their `cells`), each once.
        private void WriteHistoryChoices(List<Dictionary<string, object>> rows, List<string[]> cells)
        {
            if (historyByConversation == null) return;
            var conversations = new List<KeyValuePair<string, string>>();
            var kinds = new List<KeyValuePair<string, string>>();
            var outcomes = new List<KeyValuePair<string, string>>();
            var seen = new HashSet<string>();
            for (int i = 0; i < rows.Count; i++)
            {
                var row = rows[i];
                string key = HistoryConversationKey(row, cells[i]);
                if (seen.Add("c" + key)) conversations.Add(new KeyValuePair<string, string>(key, cells[i].Length > 0 ? cells[i][0] ?? "" : ""));
                key = HistoryKindKey(row);
                if (seen.Add("k" + key)) kinds.Add(new KeyValuePair<string, string>(key, HistoryKindWords(row, cells[i])));
                key = HistoryOutcomeKey(row, cells[i]);
                if (seen.Add("o" + key)) outcomes.Add(new KeyValuePair<string, string>(key, HistoryOutcomeWords(row, cells[i])));
            }
            HistoryChoices(historyByConversation, S("history.filter.all_conversations", "All conversations"), conversations);
            HistoryChoices(historyByKind, S("history.filter.all_kinds", "All kinds"), kinds);
            HistoryChoices(historyByOutcome, S("history.filter.all_outcomes", "All outcomes"), outcomes);
        }

        /// The line over History's list once it is filled: nothing to list says so, and so does a list the filters have
        /// emptied; Clear filters offered while a filter narrows it.
        private void ShowHistoryEmpty()
        {
            if (historyList == null) return;
            bool none = historyList.Items.Count == 0;
            bool filtered = none && historyAll.Count > 0 && HistoryFiltered();
            historyEmpty.Text = filtered ? S("history.filter.none", "Nothing in History matches these filters.")
                                         : S("history.empty", "No recoveries yet");
            historyEmpty.Visible = none;
            if (historyFiltersClear != null) historyFiltersClear.Enabled = HistoryFiltered();
        }

        /// How many of every row History has are recoveries a person can act on (RecoveryRows), filtered out or not: what
        /// Clear history clears.
        private int HistoryRecoveries()
        {
            int found = 0;
            foreach (var row in historyAll)
                if (row != null && !IsDemo(row) && !EditionRow(row)) found++;
            return found;
        }

        /// Every row History has, filtered out or not (the advanced edition's Clear history counts the recoveries in it).
        private List<Dictionary<string, object>> HistoryRows()
        {
            return historyAll;
        }

        private void Send(string command, string argument)
        {
            CallAsync(command, argument, delegate(Dictionary<string, object> reply)
            {
                Report(reply);
                RefreshAfterChange();
            });
        }

        private bool Confirm(string question, string affirm)
        {
            return question == null || Say(question, affirm);
        }

        /// A notice: one sentence and one button that closes it.
        private void Tell(string text)
        {
            Say(text, null);
        }
    }
}
