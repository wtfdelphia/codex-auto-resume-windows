// Codex Auto Resume - the layout audit: the window checking its own layout, on demand.
//
// Run by tests/test_gui_layout.py in every language at every scaling, and never by the window
// a person opens. It reports what overlaps, what is clipped and what is off its card, in the
// window's own measurements rather than a screenshot's.

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows.Forms;
using System.Windows.Forms.Automation;

namespace CodexAutoResume
{
    internal sealed partial class SettingsForm
    {
        // ------------------------------------------------------------------ layout audit
        private static readonly System.Reflection.MethodInfo OwnState =
            typeof(Control).GetMethod("GetState", System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Instance);

        /// Every place the window's layout cuts something off, at `scale` and in the language of
        /// `stringsJson`: one line each, and an empty string when there is none.
        ///
        /// The window is built as it opens, at its opening size, with the Custom message and its
        /// per-kind editor showing, and every page and every Settings section is laid out in turn -
        /// filled from `snapshotJson`, a dashboard reply, when one is given, and the Diagnostics
        /// page's Codex compatibility card from the registry view the reply carries under
        /// `compatibility`, with the longest answer a refresh gives beside its button. It is never shown - it
        /// is not even a top-level window - and nothing is sent to it. Another scaling is stood in
        /// for this machine's by scaling DpiScale and the fonts together, which matched a real
        /// 144-DPI window to the pixel when the v0.6.4 clipping was measured. Reported are:
        ///   * a control that reaches past a container that does not scroll, or past the side of a
        ///     page that scrolls up and down;
        ///   * a page that would scroll sideways;
        ///   * the Overview, Pending or History scrolling at all (AuditScrolling);
        ///   * the Overview's rows against what FitOverview gives them (AuditRows): under the last row anything but the
        ///     page's own padding, as every page keeps under its last card - cards reaching into it, or a dead band over
        ///     it - rows of different heights where the page has room for them alike, cards in a row of different
        ///     heights, and a card taller than its content sits comfortably in;
        ///   * a name of Right now that wraps (AuditNames): its card has room for them whole;
        ///   * the Overview in the shortest window its rows' own tallest cards fit (AuditShortest) scrolling, leaving
        ///     space under its rows, cutting a card or its content off or putting a button out of its corner or over
        ///     text - or a window a pixel shorter not scrolling;
        ///   * a button an Overview card leads to (Lead) that is not within a pixel of its card's inner bottom-LEFT
        ///     corner, or that covers a line of text or has one within the scale's medium step above it (AuditLead);
        ///   * a button pinned to the bottom right of a block - the header's Start button, shown for it since the
        ///     watcher in a dashboard reply is running, and the Custom messages' Clear buttons - that is not within a
        ///     pixel of that corner, or that covers a line of text in its block (AuditPin);
        ///   * a list - Pending, History, and the Timeline dialog's - whose columns are wider than it is, which is what
        ///     shows a horizontal scroll bar, with the rows of the reply and with none (AuditLists): at the opening size
        ///     its columns share its width;
        ///   * a drop-down that is not one field high;
        ///   * text, a list's columns or other content that needs more room than it is drawn in,
        ///     and a status light too small for its glow;
        ///   * the header's light not spanning its two lines, not centred on the pair, or not where it has always
        ///     stood (AuditHero), with the Start button shown and without it;
        ///   * v0.6.11: a control a person can act on, on any page, Settings section or dialog, with no name a screen
        ///     reader says (AuditSpoken).
        /// tests/test_gui_layout.py runs it in every language at five scalings.
        ///
        /// v0.6.10: it also writes down where everything is on every page and Settings section it lays out
        /// (AuditedGeometry), in the design the palette was given (Palette.AdoptDesign). A design changes paint and
        /// never layout, so that record is the same in every design: tests/test_gui_v0610_designs.py holds it to that,
        /// and so the audit of one design is the audit of all four.
        internal static string LayoutAudit(string schemaJson, string settingsJson, string stringsJson, string snapshotJson, double scale)
        {
            return LayoutAuditAt(schemaJson, settingsJson, stringsJson, snapshotJson, scale, 1.0);
        }

        /// v0.6.11: the same at Windows' text size `text` - 1 to 2.25, "Make text bigger" - drawn as the window draws it
        /// (SettingsForm.AdoptTextSize, TextScale.Apply): the whole window that many times larger, words and what holds
        /// them alike, every check as at any other scaling. And every control a person can act on is held to a name a
        /// screen reader can say (AuditSpoken), at every text size and scaling alike.
        internal static string LayoutAuditAt(string schemaJson, string settingsJson, string stringsJson, string snapshotJson,
                                             double scale, double text)
        {
            var findings = new List<string>();
            AuditedSpoken = 0;
            AuditedPins = 0;
            AuditedLists = 0;
            AuditedCards = "";
            AuditedNotes = 0;
            AuditedShortest = 0;
            AuditedBand = -1;
            AuditedHero = 0;
            AuditedCaption = 0;
            AuditedCaptionGeometry = "";
            AuditedTitleRows = 0;
            AuditedDialogCards = 0;
            AuditedAlike = 0;
            AuditedWraps = 0;
            AuditedPower = 0;
            var geometry = new StringBuilder();
            AuditedGeometry = "";
            System.Reflection.FieldInfo fallback = typeof(Control).GetField("defaultFont",
                System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Static);
            Font defaultBefore = Control.DefaultFont;
            Font baseBefore = Soft.BaseFont;
            try
            {
                dpiScale = scale * Math.Max(1.0, text);
                float factor = (float)(scale / SystemScale);
                double read = TextScale.Read();
                Font box = TextScale.Apply(SystemFonts.MessageBoxFont, read, text);
                var windowFont = new Font(box.FontFamily, box.SizeInPoints * factor, box.Style, GraphicsUnit.Point);
                // An unparented control measures in Control.DefaultFont, which follows the display too.
                Font fallen = TextScale.Apply(defaultBefore, read, text);
                if (fallback != null)
                    fallback.SetValue(null, new Font(fallen.FontFamily, fallen.SizeInPoints * factor,
                                                     fallen.Style, GraphicsUnit.Point));
                var catalog = Json.Parse(stringsJson) as Dictionary<string, object>;
                var schema = Json.Parse(schemaJson) as List<object>;
                var current = Json.Parse(settingsJson) as Dictionary<string, object>;
                var snapshot = string.IsNullOrEmpty(snapshotJson) ? null : Json.Parse(snapshotJson) as Dictionary<string, object>;
                // A bridge rooted where nothing is: anything that still asked it would fail at once.
                string nowhere = Path.Combine(Path.GetTempPath(), "codex-auto-resume-layout-audit-" + Guid.NewGuid().ToString("N"));
                using (var form = new SettingsForm(new PersistentBridge(nowhere, new Bridge(nowhere)), catalog, windowFont))
                {
                    form.auditing = true;
                    // A child of Windows' parking window rather than a window of its own, so the
                    // screen it would open on neither clamps its size nor ever shows it.
                    form.TopLevel = false;
                    form.MinimumSize = Size.Empty;
                    form.ClientSize = form.OpeningClient;
                    form.BuildEditors(schema, current);
                    // Held by the window, so each page is filled from it as the page is built (PageFor).
                    if (snapshot != null) form.ApplySnapshot(snapshot);
                    // The Diagnostics page's Codex compatibility card with the most it shows: the view the reply carries
                    // beside the dashboard's own parts, when it carries one (the bridge answers it on its own, so the card
                    // keeps it for when it is built), and beside its button the longest answer a refresh can give.
                    var compatibility = snapshot == null ? null : Map(snapshot, "compatibility");
                    if (compatibility != null) form.ApplyCompatibility(compatibility, false);
                    string longest = "";
                    foreach (string outcome in new[] { "refreshed", "refused", "unavailable", "incomplete", "failed", "busy" })
                    {
                        string said = form.CompatibilitySaid(outcome, "1234", "unevidenced_verified");
                        if (said.Length > longest.Length) longest = said;
                    }
                    form.SetCompatNote(longest);
                    foreach (string page in PageOrder)
                    {
                        form.ShowPage(page);
                        // v0.6.11: the State folder's longest answer and the sentence under it, as the bridge would give
                        // them (LoadStateAccess asks nothing while auditing).
                        if (page == "diagnostics") form.ApplyStateAccess("shared");
                        // v0.6.17: and whether the watcher and this window run inside another app at its longest - both
                        // inside, in two apps - with the sentence under the facts (LoadHostApp asks nothing either).
                        if (page == "diagnostics") form.ApplyHostApp(AuditHostApp());
                        if (page != "settings")
                        {
                            Geometry(page, form, geometry);
                            form.Audit(page, findings);
                            AuditSpoken(page, form, findings);
                            form.AuditScrolling(page, findings);
                            if (page == "overview")
                            {
                                form.AuditRows(page, true, findings);
                                form.AuditNames(page, findings);
                            }
                            form.AuditPins(page, findings);
                            if (page == "overview") form.AuditShortest(findings);
                            if (page == "pending" || page == "history") form.AuditLists(page, findings);
                            continue;
                        }
                        foreach (string section in SectionOrder)
                        {
                            form.ShowSection(section);
                            Geometry("settings/" + section, form, geometry);
                            form.Audit("settings/" + section, findings);
                            AuditSpoken("settings/" + section, form, findings);
                            form.AuditPins("settings/" + section, findings);
                        }
                        // v0.6.12: the power action's card again, in the longest each of its lines says (AuditPower).
                        form.AuditPower(findings);
                        form.ShowSection(SectionOrder[SectionOrder.Length - 1]);
                    }
                    // The lists again with no rows at all, as a first installation or an unreadable store shows them: the
                    // columns then share the list's width by their headings alone - the person saw v0.6.4's empty Pending
                    // list with Windows' white bar under it (AuditLists). Then the Timeline dialog's list, built and never
                    // shown.
                    if (snapshot != null)
                    {
                        form.ApplySnapshot(WithoutRows(snapshot));
                        foreach (string page in new[] { "pending", "history" })
                        {
                            form.ShowPage(page);
                            form.Audit(page + " with no rows", findings);
                            form.AuditLists(page + " with no rows", findings);
                        }
                        // v0.6.11: Diagnostics again for a watcher that stopped on another day, whose Watcher then says how
                        // and when - the longest a Health fact says.
                        foreach (string ended in new[] { "memory_guard", "unexpected" })
                        {
                            form.ApplySnapshot(WithStoppedWatcher(snapshot, ended));
                            form.ShowPage("diagnostics");
                            // The watcher button says Start watcher while it is stopped (FollowWatcher), as it is audited.
                            form.FollowWatcher(false);
                            form.Audit("diagnostics with a watcher stopped (" + ended + ")", findings);
                            form.FollowWatcher(true);
                        }
                        // v0.6.26 (fourth-round design lead): and Codex changed - the watcher's own judge saying the most it
                        // says (WithCodexChanged): the Right now line, the Pending rows' overlay and Diagnostics' callout.
                        form.AuditCodexChanged(snapshot, findings);
                        form.ApplySnapshot(snapshot);
                        form.AuditTimeline(snapshot, findings);
                        // v0.6.11: and the Log dialog's list, built with lines as long as the log writes them, and the
                        // dialog of a conversation's own message, built for the reply's first waiting recovery.
                        form.AuditLogs(findings);
                        // v0.6.12: and Install another version...'s list, built and filled with a fixed answer - never
                        // asked for, so no audit reaches GitHub.
                        form.AuditVersions(findings);
                        form.AuditConversationMessage(snapshot, findings);
                        // v0.6.16-beta.3: and the dialog of a waiting task's words for this time, built the same way.
                        form.AuditOnceWords(snapshot, findings);
                        // v0.6.27: and the dialog of History's date filter for a period of the person's own.
                        form.AuditHistoryPeriod(findings);
                    }
                    // v0.6.11: the dialog of a value of the person's own, of each kind the schema offers (SettingsOwn.cs).
                    form.AuditOwnValues(schema, findings);
                    // Start watcher shows only while the watcher is stopped, in the Right now card in Pause's place
                    // (v0.6.24-beta.2, PlaceStartButton): shown for this, and the watcher's state put back.
                    bool wasOff = form.watcherOff;
                    form.ShowPage("overview");
                    form.watcherOff = true;
                    form.ShowWatcherAction();
                    Materialise(form);
                    form.PerformLayout();
                    form.AuditPins("overview with Start", findings);
                    AuditSpoken("overview with Start", form, findings);
                    form.AuditWatcherAction(findings);
                    // The header with the watcher off, its state only (and below, with it running).
                    form.AuditHero("header with the watcher off", findings);
                    form.AuditCaption("header with the watcher off", findings);
                    form.watcherOff = wasOff;
                    form.ShowWatcherAction();
                    form.PerformLayout();
                    form.AuditHero("header", findings);
                    form.AuditCaption("header", findings);
                    // v0.6.24-beta.2: the version's pill at the end of the tabs, clear of every tab (FitVersionPill).
                    form.AuditPill(findings);
                    // v0.6.24-beta.2: as much room above the tab row as below it, on every page (AuditTabRow).
                    form.AuditTabRow(findings);
                    // The reopen note, beside every button of the Settings page's save card, at the opening width
                    // and at the narrowest the window goes: 800 wide, less a sizable frame's 8 px on each side -
                    // each in both orders a window comes to a width in (AuditReopenNote).
                    form.AuditReopenNote(form.Px(OpeningWidth), findings);
                    form.AuditReopenNote(form.Px(800) - form.Px(16), findings);
                    AuditedGeometry = geometry.ToString();
                }
            }
            finally
            {
                dpiScale = SystemScale;
                if (fallback != null) fallback.SetValue(null, defaultBefore);
                Soft.BaseFont = baseBefore;
            }
            return string.Join("\n", findings.ToArray());
        }

        /// How many states of the power action's card the last LayoutAudit laid out (AuditPower), so that a quiet report
        /// is known to have looked at them.
        internal static int AuditedPower;

        /// v0.6.12: Settings > General with the power action's card (SettingsPower.cs) in the longest it says, as the
        /// bridge could put it there - it asks nothing while auditing: counting down to a shut down, with a reason for
        /// each action Windows does not offer and the longest outcome of a last batch; armed and waiting, with the
        /// longest reason it waits in this language; and an administrator's DisablePowerAction on an account Windows
        /// lets do none of them. Each action in turn (v0.6.14), since each says its own sentence on the switch - on, and
        /// counting down to it - and German, French, Russian and Ukrainian say sleep and hibernate longest. All of it at
        /// the window's opening width and, the card alone, at its narrowest - 800 wide, less a sizable frame's 8 px each
        /// side, as the reopen note is held there (AuditReopenNote) - where the switch's line wraps rather than be cut.
        /// tests/test_gui_power_action.py holds it to 150 % in Korean as well as every language and scaling
        /// test_gui_layout.py audits. The card is left as the page was built: nothing read yet, at the width it had.
        private void AuditPower(List<string> findings)
        {
            ShowSection("general");
            double now = Now();
            string longestWait = "stale", longestEnd = "stale";
            foreach (string word in new[] { "no_batch", "recovery_open", "delivery_unknown", "turn_running", "queued_input",
                                            "codex_unknown", "history_behind", "other_people", "person_active",
                                            "idle_unknown", "paused", "watcher", "tasks_running", "tasks_unknown" })
                if (TextRenderer.MeasureText(PowerWaitLine(word), Font).Width >
                    TextRenderer.MeasureText(PowerWaitLine(longestWait), Font).Width) longestWait = word;
            foreach (string end in new[] { "done", "failed", "skipped", "not_met", "stale", "lapsed", "unavailable" })
                if (TextRenderer.MeasureText(PowerLastLine(PowerAuditLast(end, now)), Font).Width >
                    TextRenderer.MeasureText(PowerLastLine(PowerAuditLast(longestEnd, now)), Font).Width) longestEnd = end;
            var states = new List<KeyValuePair<string, Dictionary<string, object>>>();
            foreach (string action in PowerActions)
            {
                states.Add(new KeyValuePair<string, Dictionary<string, object>>("counting down to " + action,
                    PowerAuditOptions(action, "grace", null, now + 1800, longestEnd, now, false, "no_sleep_state", "hibernate_off", null)));
                states.Add(new KeyValuePair<string, Dictionary<string, object>>("waiting (" + longestWait + ") to " + action,
                    PowerAuditOptions(action, "waiting", longestWait, 0, longestEnd, now, false, "no_sleep_state", "hibernate_off", null)));
                // v0.6.20: armed for tasks a person picked, whose switch says so in a sentence of its own (PowerTasksLine).
                var forTasks = PowerAuditOptions(action, "waiting", "tasks_running", 0, longestEnd, now, false, "no_sleep_state",
                                                 "hibernate_off", null);
                Map(Map(forTasks, "view"), "armed")["tasks"] = true;
                states.Add(new KeyValuePair<string, Dictionary<string, object>>("for the tasks picked, waiting to " + action,
                                                                                forTasks));
            }
            states.Add(new KeyValuePair<string, Dictionary<string, object>>("managed, with no privilege",
                PowerAuditOptions("shut_down", null, null, 0, longestEnd, now, true, "no_privilege", "no_privilege", "no_privilege")));
            foreach (KeyValuePair<string, Dictionary<string, object>> state in states)
            {
                ApplyPowerOptions(state.Value);
                Audit("settings/general with the power action " + state.Key, findings);
                AuditSpoken("settings/general with the power action " + state.Key, this, findings);
                AuditedPower++;
            }
            int opening = ClientSize.Width;
            ClientSize = new Size(Px(800) - Px(16), ClientSize.Height);
            foreach (KeyValuePair<string, Dictionary<string, object>> state in states)
            {
                ApplyPowerOptions(state.Value);
                Materialise(this);
                PerformLayout();
                string where = "settings/general with the power action " + state.Key + " at the narrowest";
                Walk(powerCard, where + "/" + AuditName(powerCard), findings);
                AuditedPower++;
            }
            ClientSize = new Size(opening, ClientSize.Height);
            powerOffered = null;
            ApplyPowerOptions(null);
            Materialise(this);
            PerformLayout();
        }

        private static Dictionary<string, object> PowerAuditLast(string end, double now)
        {
            var last = new Dictionary<string, object>();
            last["action"] = "shut_down";
            last["result"] = end;
            // Another day's, which the clock writes with its date.
            last["at"] = now - 2 * 86400;
            return last;
        }

        /// A `power-action` answer: armed to do `action` when each recovery ended, however it ended, every time, in
        /// `phase` (or not armed, for null), with the three actions' reasons (null: offered).
        private static Dictionary<string, object> PowerAuditOptions(string action, string phase, string waiting, double until,
                                                                   string end, double now, bool managed, string sleep,
                                                                   string hibernate, string shutDown)
        {
            var view = new Dictionary<string, object>();
            if (phase != null)
            {
                var armed = new Dictionary<string, object>();
                armed["action"] = action;
                armed["after"] = "handed_over_too";
                armed["repeat"] = "always";
                armed["grace_seconds"] = 1800.0;
                armed["armed_at"] = now - 3600;
                armed["since"] = now - 3600;
                view["armed"] = armed;
                var shown = new Dictionary<string, object>();
                shown["phase"] = phase;
                shown["waiting_for"] = waiting;
                shown["grace_until"] = until > 0 ? (object)until : null;
                view["shown"] = shown;
            }
            view["last"] = PowerAuditLast(end, now);
            var actions = new List<object>();
            string[] reasons = { sleep, hibernate, shutDown };
            for (int index = 0; index < PowerActions.Length; index++)
            {
                var choice = new Dictionary<string, object>();
                choice["value"] = PowerActions[index];
                choice["available"] = reasons[index] == null;
                choice["reason"] = reasons[index];
                actions.Add(choice);
            }
            var options = new Dictionary<string, object>();
            options["view"] = view;
            options["actions"] = actions;
            options["managed"] = managed;
            options["upgrade_pending"] = false;
            return options;
        }

        /// Where everything was, page by page, as the last LayoutAudit laid it out (v0.6.10): one line per control
        /// that takes room - its place among its parent's controls, its type, its bounds, its margin and its padding -
        /// under a line naming the page or section. Empty before the first audit.
        internal static string AuditedGeometry = "";

        /// The layout of everything `form` has made room for, into `into`, under `where`: what a design may never
        /// change. Colours, radii and shadows are not in it - they are the design's to change.
        private static void Geometry(string where, Control form, StringBuilder into)
        {
            into.Append("== ").Append(where).Append('\n');
            GeometryOf(form, "", into);
        }

        private static void GeometryOf(Control parent, string path, StringBuilder into)
        {
            for (int index = 0; index < parent.Controls.Count; index++)
            {
                Control child = parent.Controls[index];
                if (!OwnVisible(child)) continue;
                string here = path + "/" + index.ToString(CultureInfo.InvariantCulture) + ":" + child.GetType().Name;
                Rectangle bounds = child.Bounds;
                into.Append(here).Append(' ')
                    .Append(string.Format(CultureInfo.InvariantCulture, "{0},{1},{2},{3}", bounds.X, bounds.Y, bounds.Width, bounds.Height))
                    .Append(" m").Append(Sides(child.Margin)).Append(" p").Append(Sides(child.Padding)).Append('\n');
                GeometryOf(child, here, into);
            }
        }

        private static string Sides(Padding sides)
        {
            return string.Format(CultureInfo.InvariantCulture, "{0},{1},{2},{3}", sides.Left, sides.Top, sides.Right, sides.Bottom);
        }

        /// Every way the Overview gives way as the watcher's state changes under it, at `scale` and in the
        /// language of `stringsJson`: one line each, and an empty string when there is none (v0.6.4).
        ///
        /// `statesJson` is a list of [name, dashboard reply] pairs. The window is built as LayoutAudit builds it,
        /// the Overview from the first reply - as a window opens on a watcher already in that state - and each
        /// reply after it is applied to the page already laid out, as a refresh does. Last, the window is made
        /// shorter than the page needs, so the soft bar shows, and given its opening height back. Reported are, at
        /// the opening size after every step:
        ///   * the Overview scrolling;
        ///   * the Overview's rows not as FitOverview gives them - anything but the page's own padding under the last
        ///     row, rows of different heights, a card that floats (AuditRows) - as a first installation shows it too;
        ///   * a name of Right now that wraps (AuditNames);
        ///   * an Overview button (Lead) out of its card's bottom-left corner, over its text or crowding it;
        ///   * Right now laid out differently from the first step - its size, or the height it needs at its width,
        ///     which is what shows a line that moved while its row kept its share of the page. In v0.6.4 the audit found
        ///     German and French scrolling in states LayoutAudit's reply never shows;
        ///   * a shorter window that did not scroll, which would leave the last step proving nothing.
        /// tests/test_gui_layout.py runs it in every language at five scalings.
        internal static string OverviewStatesAudit(string stringsJson, string statesJson, double scale)
        {
            var findings = new List<string>();
            AuditedStates = 0;
            AuditedBand = -1;
            System.Reflection.FieldInfo fallback = typeof(Control).GetField("defaultFont",
                System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Static);
            Font defaultBefore = Control.DefaultFont;
            Font baseBefore = Soft.BaseFont;
            try
            {
                dpiScale = scale;
                float factor = (float)(scale / SystemScale);
                Font box = SystemFonts.MessageBoxFont;
                var windowFont = new Font(box.FontFamily, box.SizeInPoints * factor, box.Style, GraphicsUnit.Point);
                if (fallback != null)
                    fallback.SetValue(null, new Font(defaultBefore.FontFamily, defaultBefore.SizeInPoints * factor,
                                                     defaultBefore.Style, GraphicsUnit.Point));
                var catalog = Json.Parse(stringsJson) as Dictionary<string, object>;
                var states = Json.Parse(statesJson) as List<object>;
                string nowhere = Path.Combine(Path.GetTempPath(), "codex-auto-resume-layout-audit-" + Guid.NewGuid().ToString("N"));
                using (var form = new SettingsForm(new PersistentBridge(nowhere, new Bridge(nowhere)), catalog, windowFont))
                {
                    form.auditing = true;
                    form.TopLevel = false;
                    form.MinimumSize = Size.Empty;
                    var opening = form.OpeningClient;
                    form.ClientSize = opening;
                    Size planned = Size.Empty;
                    int needs = 0;
                    string first = null, last = null;
                    foreach (object item in states ?? new List<object>())
                    {
                        var pair = item as List<object>;
                        if (pair == null || pair.Count != 2) continue;
                        last = Convert.ToString(pair[0], CultureInfo.InvariantCulture);
                        var reply = pair[1] as Dictionary<string, object>;
                        if (reply != null) form.ApplySnapshot(reply);
                        if (first == null)
                        {
                            form.ShowPage("overview");
                            first = last;
                        }
                        form.AuditState(last, first, ref planned, ref needs, findings);
                    }
                    if (first == null) return "no states :: nothing was audited";
                    // 40 px shorter than the page needs: at the opening size its rows and the space under them take
                    // whatever the page has past that (FitOverview), so 40 px off the window alone may still fit.
                    var page = form.pages["overview"] as SoftPage;
                    int spare = page == null ? 0 : Math.Max(0, page.ClientSize.Height - page.Extent);
                    form.ClientSize = new Size(opening.Width, opening.Height - spare - form.Px(40));
                    Materialise(form);
                    form.PerformLayout();
                    if (page == null || !page.Overflowing)
                        findings.Add("overview :: a window 40 px shorter than the page needs did not scroll, so its round trip proves nothing");
                    form.ClientSize = opening;
                    form.AuditState(last + ", after the window was made shorter and taller again", first, ref planned, ref needs, findings);
                }
            }
            finally
            {
                dpiScale = SystemScale;
                if (fallback != null) fallback.SetValue(null, defaultBefore);
                Soft.BaseFont = baseBefore;
            }
            return string.Join("\n", findings.ToArray());
        }

        /// How many steps the last OverviewStatesAudit measured, so that a quiet report is known to have looked.
        internal static int AuditedStates;

        /// The Overview laid out as it is now, against what OverviewStatesAudit holds it to.
        private void AuditState(string state, string first, ref Size planned, ref int needs, List<string> findings)
        {
            Materialise(this);
            PerformLayout();
            AuditedStates++;
            string where = "overview (" + state + ")";
            var page = pages["overview"] as SoftPage;
            if (page != null && page.Overflowing)
                findings.Add(where + " :: the page scrolls, " + page.Extent + " high in " + page.ClientSize.Height);
            foreach (KeyValuePair<Control, Control> pair in led)
                if (Showing(pair.Key)) AuditLead(where, pair.Key, pair.Value, Px(LeadGap), findings);
            AuditRows(where, true, findings);
            AuditNames(where, findings);
            Control block = toggleButton.Parent;
            if (block == null) return;
            int needed = block.GetPreferredSize(new Size(block.Width, 0)).Height;
            if (planned.IsEmpty)
            {
                planned = block.Size;
                needs = needed;
            }
            else if (block.Size != planned || needed != needs)
                findings.Add(where + " :: Right now is laid out " + block.Size + ", needing " + needed + ", where it was " + planned +
                             ", needing " + needs + ", for " + first);
        }

        /// How far the Overview's rows and the space under them may be from what FitOverview gives them, for the pixel a
        /// table's shares round away: logical pixels.
        internal const int BandTolerance = 3;

        /// The most space, in device pixels, any Overview the last LayoutAudit or OverviewStatesAudit laid out at the
        /// opening size left under its last row past the page's own padding; -1 before one did.
        internal static int AuditedBand;

        /// The most space, in logical pixels, an Overview at the opening size may leave under its last row past the page's
        /// own padding when its rows already have all the room OverviewComfort gives them: the 30 px the opening height adds
        /// to v0.6.24-beta.2's 588 (OpeningHeight 618, the maintainer's decision of 2026-11-18), which the cards do not take,
        /// and 6 px for a font whose lines are shorter than the ones measured. At 588 the rows left no band under them; so
        /// at 618 the band is what those 30 px have left once the rows are at comfort - measured in every language at 100
        /// to 200 % and at text sizes to 225 %: 12 px at 100 % in English and Korean, 28 px at 200 %, and at most 33 px in
        /// Traditional Chinese, whose lines are the shortest (200 % at text size 225 %). It is the maintainer's choice (the cards
        /// keep their comfortable height), not a defect, so it is not reported up to this number; past it, with the rows
        /// as FitOverview laid them out, the page has a dead band, as before. A card floating, or rows short of what they
        /// hold, are reported on their own (AuditRows).
        internal const int OpeningBandMax = 36;

        /// The Overview's cards against the page they stand on (FitOverview), unless the page scrolls, which
        /// AuditScrolling reports:
        ///   * a card shorter or taller than another in its row;
        ///   * a card that floats: taller than the tallest row needs and OverviewComfort, what it holds hanging in space
        ///     above its button;
        ///   * at the opening size (`opening`): under the last row anything but the page's own padding - the mirror of
        ///     the padding over the first row, and what every page keeps under its last card - cards reaching into it,
        ///     or a dead band over it (the review found 41 px above the footer where Pending and History leave 27, and 87
        ///     on a first installation). What is left once the rows are as tall as comfort allows is space by design
        ///     (OverviewHeights). And rows of different heights where the page has room for them alike;
        ///   * in a window only as tall as the rows need (not `opening`): space under the last row, which the rows
        ///     should have had.
        private void AuditRows(string where, bool opening, List<string> findings)
        {
            Control built;
            var page = pages.TryGetValue("overview", out built) ? built as SoftPage : null;
            if (page == null || page.Overflowing) return;
            TableLayoutPanel table = OverviewGrid(page);
            if (table == null)
            {
                findings.Add(where + " :: holds no grid of cards");
                return;
            }
            int bottom = 0, tolerance = Px(BandTolerance), comfort = Px(OverviewComfort), rest = page.Padding.Bottom;
            var tallest = new Dictionary<int, int>();
            var shortest = new Dictionary<int, int>();
            var needs = new Dictionary<int, int>();
            foreach (Control card in table.Controls)
            {
                if (!OwnVisible(card)) continue;
                bottom = Math.Max(bottom, table.Top + card.Bottom);
                int row = table.GetPositionFromControl(card).Row;
                int seen, need = card.GetPreferredSize(new Size(card.Width, 0)).Height;
                tallest[row] = tallest.TryGetValue(row, out seen) ? Math.Max(seen, card.Height) : card.Height;
                shortest[row] = shortest.TryGetValue(row, out seen) ? Math.Min(seen, card.Height) : card.Height;
                needs[row] = needs.TryGetValue(row, out seen) ? Math.Max(seen, need) : need;
            }
            int most = 0;
            foreach (int need in needs.Values) most = Math.Max(most, need);
            bool capped = false;
            foreach (Control card in table.Controls)
            {
                if (!OwnVisible(card)) continue;
                if (card.Height > most + comfort + tolerance)
                    findings.Add(where + "/" + AuditName(card) + " :: floats: " + card.Height + " high where the tallest row needs " + most +
                                 " and comfort allows " + comfort + " more");
                if (card.Height >= most + comfort - tolerance) capped = true;
            }
            // Past the page's own padding, which is what the page keeps under its last card.
            int band = page.ClientSize.Height - page.Padding.Bottom - bottom;
            if (opening)
            {
                AuditedBand = Math.Max(AuditedBand, band);
                if (band < -tolerance)
                    findings.Add(where + " :: leaves only " + (band + rest) + " px under its last row, where the page's rhythm is " + rest +
                                 ": its cards end at " + bottom + " in a page " + page.ClientSize.Height + " high");
                else if (band > tolerance && !capped)
                    findings.Add(where + " :: leaves an empty band " + (band + rest) + " px high under its last row, where the page's rhythm is " +
                                 rest + " and its cards could be taller: they end at " + bottom + " in a page " + page.ClientSize.Height + " high");
                else if (band > Px(OpeningBandMax) + tolerance)
                    findings.Add(where + " :: leaves an empty band " + (band + rest) + " px high under its last row, where the page's rhythm is " +
                                 rest + " and the opening height adds at most " + Px(OpeningBandMax) + " past its cards' comfort: they end at " + bottom +
                                 " in a page " + page.ClientSize.Height + " high");
            }
            else if (band > tolerance)
                findings.Add(where + " :: leaves " + band + " px under its last row, which its rows need: its cards end at " + bottom +
                             " in a page " + page.ClientSize.Height + " high");
            int lowest = int.MaxValue, highest = 0, free = Math.Max(0, band);
            foreach (KeyValuePair<int, int> row in tallest)
            {
                if (shortest[row.Key] != row.Value)
                    findings.Add(where + " :: row " + row.Key + " holds cards " + shortest[row.Key] + " and " + row.Value + " high");
                lowest = Math.Min(lowest, row.Value);
                highest = Math.Max(highest, row.Value);
                free += row.Value;
            }
            if (opening && tallest.Count > 1 && highest - lowest > 1 && free >= tallest.Count * most)
                findings.Add(where + " :: its rows' cards are " + lowest + " and " + highest + " high, where the page has room for all of them " +
                             most + " high");
        }

        /// The Overview's grid of cards, or null.
        private static TableLayoutPanel OverviewGrid(SoftPage page)
        {
            TableLayoutPanel grid = null;
            if (page != null)
                foreach (Control child in page.Controls)
                    if (OwnVisible(child) && child is TableLayoutPanel) grid = (TableLayoutPanel)child;
            return grid;
        }

        /// Every name of Right now's facts that wraps. The button stands under the facts (Lead), so they have the card's
        /// whole width in every language and state, at the opening size and in the shortest window the Overview fits.
        private void AuditNames(string where, List<string> findings)
        {
            foreach (KeyValuePair<Label, int> name in WrappedNames())
                findings.Add(where + "/" + AuditName(name.Key) + " :: wraps, " + name.Key.Height + " high where its words on one line are " +
                             name.Value + ", though its card has room for it whole");
        }

        /// The names of Right now's facts taller than their words on one line, each with that height.
        private List<KeyValuePair<Label, int>> WrappedNames()
        {
            var wrapped = new List<KeyValuePair<Label, int>>();
            TableLayoutPanel facts = nowFacts;
            if (facts == null) return wrapped;
            bool isName = true;
            using (var twin = new Label())
            {
                twin.AutoSize = true;
                foreach (Control cell in facts.Controls)
                {
                    if (!OwnVisible(cell)) continue;
                    var label = cell as Label;
                    if (isName && label != null && !string.IsNullOrEmpty(label.Text))
                    {
                        twin.Font = label.Font;
                        twin.Padding = label.Padding;
                        twin.UseMnemonic = label.UseMnemonic;
                        twin.Text = label.Text;
                        int line = twin.GetPreferredSize(Size.Empty).Height;
                        if (label.Height > line) wrapped.Add(new KeyValuePair<Label, int>(label, line));
                    }
                    isName = !isName;
                }
            }
            return wrapped;
        }

        /// The client heights, in device pixels, the last LayoutAudit measured the Overview at in AuditShortest: the
        /// shortest window its rows' own tallest cards fit (AuditedShortest), and the one every row as tall as the
        /// tallest card would need (AuditedAlike); and how many of Right now's names wrapped in the shortest
        /// (AuditedWraps). So a quiet report is known to have measured the shortest window, and tests/test_gui_layout.py
        /// can hold it to the screens it must fit.
        internal static int AuditedShortest, AuditedAlike, AuditedWraps;

        /// The Overview in the shortest window it fits without scrolling: as tall as each row's own tallest card,
        /// measured from the cards themselves at the opening width, with no space under the rows. KeepOnScreen gives the
        /// window a height like that on a screen with less room than the opening size - 601 px on a 1920 by 1200 screen
        /// at 175% - and there the rows keep what they need and the space under them goes first (OverviewHeights).
        /// Reported, in that window: the page scrolling; space under the rows; a card shorter than it needs; a button
        /// out of its corner, over text or crowding it; anything cut off (Walk); and a window a pixel shorter that does
        /// not scroll, which would leave the height measured proving nothing. The window then has its size back.
        private void AuditShortest(List<string> findings)
        {
            Control built;
            var page = pages.TryGetValue("overview", out built) ? built as SoftPage : null;
            TableLayoutPanel grid = OverviewGrid(page);
            if (grid == null || page.Overflowing) return;
            int narrowest = int.MaxValue;
            foreach (Control card in grid.Controls)
                if (OwnVisible(card)) narrowest = Math.Min(narrowest, card.Width);
            if (narrowest == int.MaxValue) return;
            var rows = new Dictionary<int, int>();
            int tallest = 0;
            foreach (Control card in grid.Controls)
            {
                if (!OwnVisible(card)) continue;
                int row = grid.GetPositionFromControl(card).Row;
                int need = card.GetPreferredSize(new Size(narrowest, 0)).Height + card.Margin.Vertical;
                int seen;
                rows[row] = rows.TryGetValue(row, out seen) ? Math.Max(seen, need) : need;
                tallest = Math.Max(tallest, need);
            }
            Size opening = ClientSize;
            // The window around the page - header, tabs, footer - and the page's own padding. Not the grid's: that is the
            // space FitOverview keeps under the rows, which a window this short does not have.
            int around = opening.Height - page.ClientSize.Height + page.Padding.Vertical;
            int height = around;
            foreach (int need in rows.Values) height += need;
            AuditedShortest = height;
            AuditedAlike = around + tallest * rows.Count;
            string where = "overview in the shortest window, " + height + " px high";
            try
            {
                ClientSize = new Size(opening.Width, height);
                Materialise(this);
                PerformLayout();
                if (page.Overflowing)
                {
                    findings.Add(where + " :: the page scrolls, " + page.Extent + " high in " + page.ClientSize.Height +
                                 ", though its rows' own tallest cards fit");
                }
                else
                {
                    AuditRows(where, false, findings);
                    foreach (Control card in grid.Controls)
                    {
                        if (!OwnVisible(card)) continue;
                        int needs = card.GetPreferredSize(new Size(card.Width, 0)).Height;
                        if (card.Height < needs)
                            findings.Add(where + "/" + AuditName(card) + " :: is " + card.Height + " high and needs " + needs);
                    }
                    foreach (KeyValuePair<Control, Control> pair in led)
                        if (Showing(pair.Key)) AuditLead(where, pair.Key, pair.Value, Px(LeadGap), findings);
                    Walk(page, where, findings);
                    AuditedWraps = WrappedNames().Count;
                }
                ClientSize = new Size(opening.Width, height - 1);
                Materialise(this);
                PerformLayout();
                if (!page.Overflowing)
                    findings.Add(where + " :: a window a pixel shorter does not scroll, so this is not the shortest window it fits");
            }
            finally
            {
                ClientSize = opening;
                Materialise(this);
                PerformLayout();
            }
        }

        /// Lays out what is on screen as showing the window would, and adds what does not fit.
        private void Audit(string where, List<string> findings)
        {
            // A drop-down takes its real height only once it has a window, so everything on screen
            // is given one, parents first.
            Materialise(this);
            PerformLayout();
            Walk(this, where, findings);
        }

        /// Shows the reopen note with the window `width` wide, and adds it if any of what it says is cut off - it is
        /// hidden everywhere else the audit looks, and ends in an ellipsis where it does not fit.
        ///
        /// Twice, in both orders the window can come to that width in: laid out at it before the note is shown, and
        /// shown while the layout that narrows the card is still to come - which is the order a window being resized
        /// does it in, and the order the CI runner's did it in, where the card kept the height two lines of the note
        /// needed and the four lines it takes in the width it really gets were cut (v0.6.4). Each starts from the
        /// other width the audit measures, so the card is always laid out at a width that is not the one measured.
        private void AuditReopenNote(int width, List<string> findings)
        {
            // v0.6.24-beta.2: the save card is on the Settings page alone (ShowPage), where the note is said.
            bool footerShown = Soft.OwnVisible(footer);
            footer.Visible = true;
            try
            {
                AuditReopenNote(width, false, findings);
                AuditReopenNote(width, true, findings);
            }
            finally { footer.Visible = footerShown; }
        }

        private void AuditReopenNote(int width, bool beforeTheLayout, List<string> findings)
        {
            int other = width == Px(OpeningWidth) ? Px(800) - Px(16) : Px(OpeningWidth);
            ClientSize = new Size(other, ClientSize.Height);
            Materialise(this);
            PerformLayout();
            // Held back, so the note is shown while the card is still as wide as it was at `other`: the height
            // the card is given must be the one the note needs at `width`, not at the width the card has now.
            if (beforeTheLayout) SuspendLayout();
            ClientSize = new Size(width, ClientSize.Height);
            if (beforeTheLayout) ResumeLayout(false);
            ShowReopenNote(true);
            Materialise(this);
            PerformLayout();
            Size room = reopenNote.ClientSize;
            int inside = Math.Max(1, room.Width - reopenNote.Padding.Horizontal);
            int needed = TextRenderer.MeasureText(reopenNote.Lines(inside), reopenNote.Font, new Size(inside, int.MaxValue),
                                                  NoteFormat).Height;
            if (room.Width <= 0 || needed > room.Height - reopenNote.Padding.Vertical)
                findings.Add("footer/reopen note at " + width + (beforeTheLayout ? ", shown before the window was laid out" : "") +
                             " :: needs " + needed + " high, has " + room);
            ShowReopenNote(false);
            AuditedNotes++;
        }

        /// How many times the last LayoutAudit measured the reopen note in its save card - two widths in both
        /// orders - so that a quiet report is known to have looked at each of them.
        internal static int AuditedNotes;

        /// How many pinned and led controls the last LayoutAudit held to their corners, so that a quiet report is
        /// known to have looked at them.
        internal static int AuditedPins;

        /// How many times the last LayoutAudit held the header's light to its place (AuditHero), so that a quiet
        /// report is known to have looked.
        internal static int AuditedHero;

        /// The header's light where it has always stood: spanning both rows, centred between the headline and the line
        /// under it within a pixel, in its own 28 px column at the card's content, with the headline and that line
        /// starting where the column ends. v0.6.10 stood it on the headline's line alone, 14 px from the words, for a
        /// while, and gave that back: nothing a person knows moves by a few pixels.
        private void AuditHero(string where, List<string> findings)
        {
            AuditedHero++;
            TableLayoutPanelCellPosition at = hero.GetPositionFromControl(stateDot);
            if (at.Row != hero.GetPositionFromControl(headline).Row || hero.GetRowSpan(stateDot) != 2)
                findings.Add(where + " :: the light does not span the headline and the line under it");
            float cx = stateDot.Left + stateDot.Width / 2f, cy = stateDot.Top + stateDot.Height / 2f;
            float pair = (headline.Top + detail.Bottom) / 2f;
            if (Math.Abs(cy - pair) > 1)
                findings.Add(where + " :: the light's centre is at " + cy + ", the pair's at " + pair);
            if (hero.ColumnStyles.Count == 0 || (int)hero.ColumnStyles[0].Width != Px(28))
                findings.Add(where + " :: the light's column is not 28 px wide");
            // v0.6.20: mirrored (Mirror), the light stands at the card's right and the words end left of it - its twin.
            bool mirrored = Mirror.Of(hero);
            float from = mirrored ? hero.ClientSize.Width - hero.Padding.Left - cx : cx - hero.Padding.Left;
            if (Math.Abs(from - Px(28) / 2f) > 1)
                findings.Add(where + " :: the light's centre is " + from + " from the card's content" + (mirrored ? " at its right" : "") +
                             ", not " + Px(28) / 2f);
            if (mirrored ? headline.Right > stateDot.Left || detail.Right > stateDot.Left
                         : headline.Left < stateDot.Right || detail.Left < stateDot.Right)
                findings.Add(where + " :: the words start inside the light's column");
            if (2 * HaloDot.Extent > Math.Min(stateDot.Width, stateDot.Height))
                findings.Add(where + " :: the light's box is " + stateDot.Size + ", too small for its glow");
        }

        /// How the last LayoutAudit found the version's pill: "whole", "version" or "none" (FitVersionPill), for the tests.
        internal static string AuditedPill = "";

        /// v0.6.24-beta.2: the version's pill (VersionPill) clear of every page tab and inside the tab strip's row, its words
        /// whole in it, centred on the tabs within a pixel, at the strip's outer end (the left, mirrored); or (v0.6.24, the
        /// maintainer, 2026-11-18) in the header card, inside it, clear of its two lines and Brand.PillInset from its outer edge.
        /// Never hidden while there is a version to show.
        private void AuditPill(List<string> findings)
        {
            AuditedPill = PillFit;
            if (AuditedPill == "none")
            {
                if (!string.IsNullOrEmpty(versionText.Version)) findings.Add("tabs :: the version is shown nowhere");
                return;
            }
            if (AuditedPill == "header")
            {
                Rectangle at = versionPill.Bounds;
                if (!new Rectangle(Point.Empty, hero.Size).Contains(at))
                    findings.Add("header :: the version's pill " + at + " is not inside the header card " + hero.Size);
                if (at.IntersectsWith(headline.Bounds) || at.IntersectsWith(detail.Bounds))
                    findings.Add("header :: the version's pill " + at + " lies over the card's words");
                int said = versionText.GetPreferredSize(Size.Empty).Width;
                if (versionText.Width < said)
                    findings.Add("header :: the version's pill cuts its words: " + versionText.Width + " of " + said);
                AuditPillInset(findings);
                return;
            }
            var pill = new Rectangle(versionPill.Left + pillSlot.Left, versionPill.Top + pillSlot.Top, versionPill.Width, versionPill.Height);
            foreach (NavButton tab in navButtons.Values)
            {
                var face = new Rectangle(tab.Left + tab.Parent.Left, tab.Top + tab.Parent.Top, tab.Width, tab.Height);
                if (face.IntersectsWith(pill))
                    findings.Add("tabs :: the version's pill " + pill + " lies over the tab " + tab.Text + " " + face);
                float middle = face.Top + face.Height / 2f, centre = pill.Top + pill.Height / 2f;
                if (Math.Abs(middle - centre) > 1)
                    findings.Add("tabs :: the version's pill is centred at " + centre + ", the tabs at " + middle);
            }
            if (pill.Left < 0 || pill.Right > nav.ClientSize.Width || pill.Top < 0 || pill.Bottom > nav.ClientSize.Height)
                findings.Add("tabs :: the version's pill " + pill + " is not inside the tabs' row " + nav.ClientSize);
            Rectangle room = nav.DisplayRectangle;
            int outer = Mirror.Of(nav) ? pill.Left - room.Left : room.Right - pill.Right;
            if (Math.Abs(outer) > 1)
                findings.Add("tabs :: the version's pill stands " + outer + " px from the tabs' outer end");
            int words = versionText.GetPreferredSize(Size.Empty).Width;
            if (versionText.Width < words)
                findings.Add("tabs :: the version's pill cuts its words: " + versionText.Width + " of " + words);
            AuditPillInset(findings);
        }

        /// v0.6.24-beta.2 (the maintainer, 2026-11-17, row 18): the tab row's ends Brand.PillInset inside the header card's edges -
        /// the version's pill at its outer end and the first tab's face at its start - within a pixel; mirrored, the other way.
        private void AuditPillInset(List<string> findings)
        {
            int outer, start;
            PillInsets(out outer, out start);
            int inset = Px(Brand.PillInset);
            if (PillFit != "none" && Math.Abs(outer - inset) > 1)
                findings.Add("tabs :: the version's pill stands " + outer + " px inside the header card's edge, not " + inset);
            if (Math.Abs(start - inset) > 1)
                findings.Add("tabs :: the first tab stands " + start + " px inside the header card's edge, not " + inset);
        }

        /// How far inside the header card's edges the version's pill ends and the first tab's face starts, in this window's pixels.
        internal void PillInsets(out int outer, out int start)
        {
            bool mirrored = Mirror.Of(nav);
            Point card = InWindow(hero);
            Point pill = InWindow(versionPill);
            outer = mirrored ? pill.X - card.X : (card.X + hero.Width) - (pill.X + versionPill.Width);
            NavButton first = navButtons[PageOrder[0]];
            Rectangle face = first.Face;
            face.Offset(InWindow(first));
            start = mirrored ? (card.X + hero.Width) - face.Right : face.Left - card.X;
        }

        /// How the last LayoutAudit found the room round the tab row, `page:above/below;` for each page (for the tests).
        internal static string AuditedTabRow = "";

        /// v0.6.24-beta.2 (the maintainer, 2026-11-17, "촘촘하게"): on every page, from the header card's foot to the chosen tab's
        /// face and from the face to the top of the page's first card, TabRowGap each, within a pixel - so the same above
        /// and below. The page shown before is shown again after.
        private void AuditTabRow(List<string> findings)
        {
            var found = new StringBuilder();
            string before = currentPage;
            foreach (string page in PageOrder)
            {
                ShowPage(page);
                Materialise(this);
                PerformLayout();
                // The page as it is now: one laid out while hidden kept what it showed then (History's "No recoveries
                // yet" over its list, 25 px).
                LayOutAll(pages[page]);
                int above, below;
                if (!TabRowRoom(page, out above, out below))
                {
                    findings.Add("tabs :: " + page + " has no card under the tab row");
                    continue;
                }
                found.Append(page + ":" + above + "/" + below + ";");
                int gap = Px(TabRowGap);
                if (Math.Abs(above - gap) > 1 || Math.Abs(below - gap) > 1)
                    findings.Add("tabs :: " + page + ": " + above + " px above the tab row and " + below + " below it, not " + gap + " each");
            }
            AuditedTabRow = found.ToString();
            if (before != null) ShowPage(before);
        }

        /// The room above the tab row - the header card's foot to the chosen tab's face - and below it - the face to the
        /// highest card of `page` on the screen, or whatever stands above its cards - in this window's pixels.
        internal bool TabRowRoom(string page, out int above, out int below)
        {
            above = below = 0;
            NavButton tab;
            Control shown;
            if (!navButtons.TryGetValue(page, out tab) || !pages.TryGetValue(page, out shown)) return false;
            Rectangle face = tab.Face;
            face.Offset(InWindow(tab));
            int top = int.MaxValue;
            HighestCard(shown, ref top);
            if (top == int.MaxValue) return false;
            above = face.Top - (InWindow(hero).Y + hero.Height);
            below = top - face.Bottom;
            return true;
        }

        private static void LayOutAll(Control control)
        {
            control.PerformLayout();
            foreach (Control child in control.Controls) LayOutAll(child);
        }

        private void HighestCard(Control within, ref int top)
        {
            foreach (Control child in within.Controls)
            {
                if (!Soft.OwnVisible(child) || child.Width <= 0 || child.Height <= 0) continue;
                // A card, or what stands on the page itself above the cards - a field kept off them, or Settings' first
                // section, by its face as a tab is measured.
                if (child is NavButton) top = Math.Min(top, InWindow(child).Y + ((NavButton)child).Face.Top);
                else if (child is SoftCard || child.Controls.Count == 0) top = Math.Min(top, InWindow(child).Y);
                else HighestCard(child, ref top);
            }
        }

        private Point InWindow(Control control)
        {
            var at = Point.Empty;
            for (Control c = control; c != null && c != this; c = c.Parent) at.Offset(c.Left, c.Top);
            return at;
        }

        /// v0.6.24-beta.2 (the maintainer, 2026-11-17, row 17, option C): with the watcher off, Start watcher in the Right now
        /// card where Pause stands - and Pause not shown - and nothing in the header but the state.
        private void AuditWatcherAction(List<string> findings)
        {
            if (startButton.Parent == null || startButton.Parent != toggleButton.Parent)
                findings.Add("overview with Start :: Start watcher is not in the Right now card");
            if (!Showing(startButton)) findings.Add("overview with Start :: Start watcher is not shown");
            if (Showing(toggleButton)) findings.Add("overview with Start :: Pause stands beside Start watcher");
            for (Control c = startButton.Parent; c != null; c = c.Parent)
                if (c == header) findings.Add("overview with Start :: Start watcher is in the header");
        }

        internal static int AuditedCaption, AuditedTitleRows, AuditedDialogCards;
        /// Each header the caption was audited in: `where:x,y,width,height;clear;inset` - the buttons' group in the header,
        /// how far the headline ends before it, and how far the group stands in from the hero's outer edge (for the tests).
        internal static string AuditedCaptionGeometry = "";

        /// v0.6.24: the window's caption buttons (gui/SoftChrome.cs) where they stand - in the header, over the hero and
        /// its day's scene, Brand.CaptionInsetTop below the hero's top and CaptionInsetEnd in from its outer edge (the left,
        /// mirrored), minimise, maximise, close in reading order, each Brand.CaptionButtonW by CaptionButtonH - with the
        /// headline ending at least 8 px before them and the Start button clear of them.
        private void AuditCaption(string where, List<string> findings)
        {
            AuditedCaption++;
            if (chrome == null)
            {
                findings.Add(where + " :: the window has no caption buttons");
                return;
            }
            bool mirrored = Mirror.Of(this);
            CaptionButton minimize = chrome.MinimizeButton, maximize = chrome.MaximizeButton, close = chrome.CloseButton;
            // The hero where the buttons are: in the window's own coordinates (they are the window's children).
            Rectangle card = chrome.InHolder(hero);
            int headerIndex = Controls.GetChildIndex(header);
            Rectangle group = Rectangle.Empty;
            foreach (CaptionButton button in new[] { minimize, maximize, close })
            {
                if (!Soft.OwnVisible(button) || button.Parent != this)
                {
                    findings.Add(where + " :: the caption's " + button.AccessibleName + " button is not shown over the header");
                    continue;
                }
                if (button.Size != new Size(Px(Brand.CaptionButtonW), Px(Brand.CaptionButtonH)))
                    findings.Add(where + " :: the caption's " + button.AccessibleName + " button is " + button.Size);
                if (Controls.GetChildIndex(button) > headerIndex)
                    findings.Add(where + " :: the caption's " + button.AccessibleName + " button lies under the header");
                group = group.IsEmpty ? button.Bounds : Rectangle.Union(group, button.Bounds);
            }
            if (group.IsEmpty) return;
            if (mirrored ? !(close.Left < maximize.Left && maximize.Left < minimize.Left)
                         : !(minimize.Left < maximize.Left && maximize.Left < close.Left))
                findings.Add(where + " :: the caption buttons are not in reading order");
            if (group.Top - card.Top != Px(Brand.CaptionInsetTop))
                findings.Add(where + " :: the caption buttons stand " + (group.Top - card.Top) + " px below the hero's top, not " +
                             Px(Brand.CaptionInsetTop));
            int inset = mirrored ? group.Left - card.Left : card.Right - group.Right;
            if (inset != Px(Brand.CaptionInsetEnd))
                findings.Add(where + " :: the caption buttons stand " + inset + " px in from the hero's edge, not " + Px(Brand.CaptionInsetEnd));
            Rectangle words = chrome.InHolder(headline);
            int clear = mirrored ? words.Left - group.Right : group.Left - words.Right;
            if (clear < Px(8)) findings.Add(where + " :: the headline ends " + clear + " px from the caption buttons");
            // v0.6.24-beta.2: in a card two lines tall, the line under the headline starts below the caption buttons.
            if (chrome.InHolder(detail).IntersectsWith(group))
                findings.Add(where + " :: the line under the headline lies under the caption buttons");
            AuditedCaptionGeometry += where + ":" + group.X + "," + group.Y + "," + group.Width + "," + group.Height + ";" + clear + ";" +
                                      inset + "\n";
        }

        /// v0.6.24-beta.2: a dialog's title row (SoftDialog), on the dialog's own ground - no card: its strip at the dialog's
        /// top, as wide as the dialog; the row 16 px in from the dialog's edges, SoftDialog.TitleAbove below the strip's top and
        /// as far above its bottom, as tall as its words or a caption button, whichever is taller (42 logical px in all where
        /// the words are shorter than a button); the caption buttons in it at its end (the left, mirrored), centred in its
        /// height and CaptionInsetEnd in from its edge; its words starting TitleWordsInset in, not cut short of their own
        /// height and ending at least 8 px before the buttons; and the dialog's own layout below it.
        internal static void AuditTitleRow(string where, Form dialog, List<string> findings)
        {
            AuditedTitleRows++;
            var soft = dialog as SoftDialog;
            if (soft == null || soft.TitleRow == null || soft.CaptionHost == null)
            {
                findings.Add(where + " :: the dialog has no title row");
                return;
            }
            Panel strip = soft.TitleGround;
            Panel row = soft.TitleRow;
            int gap = Soft.Px(16), above = Soft.Px(SoftDialog.TitleAbove);
            // Unless the screen this runs on is smaller than the dialog, which Windows then makes smaller than what it laid
            // out (HeldByScreen): every dialog audit leaves such a one's geometry alone, as the window opens only at a text
            // size whose dialogs its screen holds (TextScale.Fitting). Its title is still asked to be there, last and below
            // nothing of its own.
            if (HeldByScreen(dialog))
            {
                if (dialog.Controls.GetChildIndex(strip) != dialog.Controls.Count - 1)
                    findings.Add(where + " :: the title's strip is not the last control the dialog holds");
                return;
            }
            if (strip.Top != 0 || strip.Left != 0 || strip.Width != dialog.ClientSize.Width)
                findings.Add(where + " :: the title's strip is at " + strip.Bounds + " in a dialog " + dialog.ClientSize.Width + " wide");
            if (row is SoftCard || row.Parent != strip)
                findings.Add(where + " :: the title row is not on the dialog's ground");
            Label words = soft.TitleWords;
            int line = Math.Max(words.Font.Height,
                                TextRenderer.MeasureText("Ag", words.Font, new Size(int.MaxValue, 0), TextFormatFlags.NoPrefix).Height);
            int tall = Math.Max(line, Soft.Px(Brand.CaptionButtonH));
            if (row.Left != gap || row.Top != above || row.Width != strip.Width - 2 * gap || row.Height != tall ||
                strip.Height != above + tall + above)
                findings.Add(where + " :: the title row is at " + row.Bounds + " in its strip " + strip.Size);
            bool mirrored = Mirror.Of(dialog);
            if (Mirror.Of(row) != mirrored)
                findings.Add(where + " :: the title row is not mirrored as its dialog is");
            ChromeHost caption = soft.CaptionHost;
            Rectangle group = Rectangle.Empty;
            foreach (CaptionButton button in new[] { caption.MinimizeButton, caption.MaximizeButton, caption.CloseButton })
            {
                if (!Soft.OwnVisible(button)) continue;
                // v0.6.24-beta.2: in the row's height, in the strip - its end may reach past the row's (the cross sets the gap).
                if (button.Parent != strip || !strip.ClientRectangle.Contains(button.Bounds) || button.Top < row.Top ||
                    button.Bottom > row.Bottom)
                    findings.Add(where + " :: the caption's " + button.AccessibleName + " button is outside the title row");
                else if (strip.Controls.GetChildIndex(button) > strip.Controls.GetChildIndex(row))
                    findings.Add(where + " :: the caption's " + button.AccessibleName + " button lies under the title row");
                group = group.IsEmpty ? button.Bounds : Rectangle.Union(group, button.Bounds);
            }
            if (group.IsEmpty)
            {
                findings.Add(where + " :: the title row has no Close button");
                return;
            }
            if (group.Top - row.Top != (row.Height - group.Height) / 2)
                findings.Add(where + " :: the caption buttons stand at " + group + " in the title row at " + row.Bounds);
            Rectangle shown = new Rectangle(row.Left + words.Left, row.Top + words.Top, words.Width, words.Height);
            // v0.6.24-beta.2 (the maintainer, 2026-11-16; live re-check 7: by ink, as the eye reads it): the title row drawn,
            // the ground before its first inked column and after its last within a pixel - the title's first letter from
            // its start edge, the Close cross's last ink from the other (mirrored, the cross first and the title last).
            if (Soft.OwnVisible(caption.CloseButton) && strip.Width > 0 && strip.Height > 0)
            {
                Point ink = TitleRowInk(soft);
                int before = ink.X, after = strip.Width - 1 - ink.Y;
                if (ink.X < 0 || Math.Abs(before - after) > 1)
                    findings.Add(where + " :: the title row's ink starts " + before + " px in from one edge and ends " + after +
                                 " px from the other");
            }
            int start = mirrored ? row.Right - shown.Right : shown.Left - row.Left;
            if (start != Soft.Px(SoftDialog.TitleWordsInset))
                findings.Add(where + " :: the title starts " + start + " px in from its row, not " + Soft.Px(SoftDialog.TitleWordsInset));
            if (words.Height < line)
                findings.Add(where + " :: the title is " + words.Height + " px high, under its line of " + line);
            int clear = mirrored ? shown.Left - group.Right : group.Left - shown.Right;
            if (clear < Soft.Px(8)) findings.Add(where + " :: the title ends " + clear + " px from the caption buttons");
            foreach (Control child in dialog.Controls)
                if (child != strip && child.Dock != DockStyle.None && Soft.OwnVisible(child) && child.Top < strip.Bottom)
                    findings.Add(where + " :: " + AuditName(child) + " starts at " + child.Top + ", inside the title's strip");
            if (dialog.Controls.GetChildIndex(strip) != dialog.Controls.Count - 1)
                findings.Add(where + " :: the title's strip is not the last control the dialog holds");
        }

        /// v0.6.24-beta.2, layout A (the maintainer, 2026-11-16, "한 카드에 모두"): under a dialog's title row, ONE card holding its
        /// content and its buttons (SoftDialog.Gather). Under the title the dialog holds the card's ground alone, which
        /// reaches the dialog's foot with nothing below the card but its own padding; every button of the dialog's own is
        /// inside the card, and they stand at its foot. A dialog the screen holds smaller than it was laid out for keeps
        /// only the first of these asked (HeldByScreen).
        internal static void AuditDialogCard(string where, Form dialog, List<string> findings)
        {
            AuditedDialogCards++;
            var soft = dialog as SoftDialog;
            SoftCard card = soft == null ? null : soft.BodyCard;
            if (card == null)
            {
                findings.Add(where + " :: the dialog's content is on no card of its own");
                return;
            }
            Control ground = card.Parent;
            foreach (Control child in dialog.Controls)
                if (child != soft.TitleGround && child != ground && Soft.OwnVisible(child))
                    findings.Add(where + " :: " + AuditName(child) + " stands on the dialog's ground, outside its card");
            if (HeldByScreen(dialog)) return;
            if (ground.Parent != dialog || ground.Bottom != dialog.ClientSize.Height)
                findings.Add(where + " :: the card's ground ends at " + ground.Bottom + " in a dialog " + dialog.ClientSize.Height + " high");
            int below = ground.ClientSize.Height - card.Bottom;
            if (below != ground.Padding.Bottom)
                findings.Add(where + " :: " + below + " px under the card, not its ground's " + ground.Padding.Bottom);
            Rectangle face = InDialog(card, dialog);
            // The buttons under the body are the dialog's answer: the lowest of them at the card's foot. A button in a line
            // above the body or in the body itself (the log's Search) stands where it is.
            int under = soft.CardContent == null ? int.MaxValue : InDialog(soft.CardContent, dialog).Bottom;
            int lowest = 0;
            foreach (Button button in DialogButtons(dialog))
            {
                if (!Soft.OwnVisible(button)) continue;
                Rectangle at = InDialog(button, dialog);
                if (!face.Contains(at))
                    findings.Add(where + " :: the " + AuditName(button) + " button at " + at + " is outside the card at " + face);
                if (at.Top >= under) lowest = Math.Max(lowest, at.Bottom);
            }
            if (lowest > 0 && face.Bottom - card.Padding.Bottom - lowest > Soft.Px(2))
                findings.Add(where + " :: the buttons end " + (face.Bottom - card.Padding.Bottom - lowest) + " px above the card's foot");
        }

        private static List<Button> DialogButtons(Control parent)
        {
            var found = new List<Button>();
            foreach (Control child in parent.Controls)
            {
                var button = child as Button;
                if (button != null) found.Add(button);
                else found.AddRange(DialogButtons(child));
            }
            return found;
        }

        private static Rectangle InDialog(Control control, Form dialog)
        {
            int x = 0, y = 0;
            for (Control up = control; up != null && up != dialog; up = up.Parent) { x += up.Left; y += up.Top; }
            return new Rectangle(x, y, control.Width, control.Height);
        }

        /// The first and last inked columns of a dialog's title row, drawn where its parts stand - its words as their label
        /// draws them (one line, from its start, ellipsis at its end), the caption buttons' glyphs at rest - on its ground
        /// (Chrome.InkColumns). Drawn here part by part, as a dialog the audit lays out is never shown to be drawn whole.
        internal static Point TitleRowInk(SoftDialog dialog)
        {
            Panel strip = dialog.TitleGround;
            Panel row = dialog.TitleRow;
            Label words = dialog.TitleWords;
            bool mirrored = Mirror.Of(dialog);
            Color ground = strip.BackColor;
            using (var drawn = new Bitmap(strip.Width, strip.Height, System.Drawing.Imaging.PixelFormat.Format32bppArgb))
            {
                using (Graphics g = Graphics.FromImage(drawn))
                {
                    g.Clear(ground);
                    var at = new Rectangle(row.Left + words.Left, row.Top + words.Top, words.Width, words.Height);
                    TextFormatFlags flags = TextFormatFlags.SingleLine | TextFormatFlags.VerticalCenter | TextFormatFlags.NoPrefix |
                                            TextFormatFlags.EndEllipsis;
                    flags |= mirrored ? TextFormatFlags.Right | TextFormatFlags.RightToLeft : TextFormatFlags.Left;
                    TextRenderer.DrawText(g, words.Text, words.Font, at, words.ForeColor, ground, flags);
                    ChromeHost caption = dialog.CaptionHost;
                    foreach (CaptionButton button in new[] { caption.MinimizeButton, caption.MaximizeButton, caption.CloseButton })
                    {
                        if (!Soft.OwnVisible(button)) continue;
                        System.Drawing.Drawing2D.GraphicsState state = g.Save();
                        g.TranslateTransform(button.Left, button.Top);
                        button.Glyph(g, Palette.Ink);
                        g.Restore(state);
                    }
                }
                return Chrome.InkColumns(drawn, ground, row.Bounds);
            }
        }

        private readonly HashSet<Control> auditedPins = new HashSet<Control>();

        /// Every pinned control on screen that is not in its corner or covers text (AuditPin), and every button an
        /// Overview card leads to that is not in its card's bottom-left corner, covers text or crowds it (AuditLead), each
        /// where it first shows.
        /// A `host-app` answer at its longest (v0.6.17): the watcher and this window inside two apps, each line said apart,
        /// and the sentence under the facts.
        private static Dictionary<string, object> AuditHostApp()
        {
            var watcher = new Dictionary<string, object>();
            watcher["state"] = "inside";
            watcher["app"] = "OpenAI.Codex";
            var window = new Dictionary<string, object>();
            window["state"] = "inside";
            window["app"] = "Claude";
            var answer = new Dictionary<string, object>();
            answer["watcher"] = watcher;
            answer["bridge"] = window;
            return answer;
        }

        private void AuditPins(string where, List<string> findings)
        {
            foreach (KeyValuePair<Control, Control> pair in pinned)
            {
                if (!Showing(pair.Key) || auditedPins.Contains(pair.Key)) continue;
                auditedPins.Add(pair.Key);
                AuditedPins++;
                AuditPin(where, pair.Key, pair.Value, findings);
            }
            foreach (KeyValuePair<Control, Control> pair in led)
            {
                if (!Showing(pair.Key) || auditedPins.Contains(pair.Key)) continue;
                auditedPins.Add(pair.Key);
                AuditedPins++;
                AuditLead(where, pair.Key, pair.Value, Px(LeadGap), findings);
            }
        }

        /// Whether a control, and everything it is in up to the window, is told to be visible.
        private bool Showing(Control control)
        {
            for (Control c = control; c != null; c = c.Parent)
            {
                if (c == this) return true;
                if (!OwnVisible(c)) return false;
            }
            return false;
        }

        /// A control pinned to the bottom right of `block` that is more than a pixel from that corner of the
        /// block inside its padding, or that lies over the text of anything else in the block.
        internal static void AuditPin(string where, Control control, Control block, List<string> findings)
        {
            string place = where + "/" + AuditName(control);
            var inner = new Rectangle(block.Padding.Left, block.Padding.Top, block.ClientSize.Width - block.Padding.Horizontal,
                                      block.ClientSize.Height - block.Padding.Vertical);
            var bounds = new Rectangle(Point.Empty, control.Size);
            for (Control c = control; c != null && c != block; c = c.Parent) bounds.Offset(c.Left, c.Top);
            // v0.6.20: mirrored (Mirror), its twin: the bottom LEFT corner, inside the mirrored padding (Mirror.Display).
            if (Mirror.Of(block))
            {
                inner = Mirror.Box(true, block.ClientSize.Width, inner);
                if (Math.Abs(bounds.Left - inner.Left) > 1 || Math.Abs(bounds.Bottom - inner.Bottom) > 1)
                    findings.Add(place + " :: is not at the bottom left of its mirrored " + AuditName(block) + ", " + bounds + " in " + inner);
            }
            else if (Math.Abs(bounds.Right - inner.Right) > 1 || Math.Abs(bounds.Bottom - inner.Bottom) > 1)
                findings.Add(place + " :: is not at the bottom right of its " + AuditName(block) + ", " + bounds + " in " + inner);
            Covered(place, control, block, Point.Empty, bounds, findings);
        }

        /// A button an Overview card leads to (Lead) that is more than a pixel from the card's inner bottom-LEFT
        /// corner, that lies over the text of anything else in the card, or that has a line of text less than `gap`
        /// above it - the clear space around it (v0.6.5).
        internal static void AuditLead(string where, Control control, Control block, int gap, List<string> findings)
        {
            string place = where + "/" + AuditName(control);
            var inner = new Rectangle(block.Padding.Left, block.Padding.Top, block.ClientSize.Width - block.Padding.Horizontal,
                                      block.ClientSize.Height - block.Padding.Vertical);
            var bounds = new Rectangle(Point.Empty, control.Size);
            for (Control c = control; c != null && c != block; c = c.Parent) bounds.Offset(c.Left, c.Top);
            // v0.6.20: mirrored (Mirror), its twin: the bottom RIGHT corner, inside the mirrored padding (Mirror.Display).
            if (Mirror.Of(block))
            {
                inner = Mirror.Box(true, block.ClientSize.Width, inner);
                if (Math.Abs(bounds.Right - inner.Right) > 1 || Math.Abs(bounds.Bottom - inner.Bottom) > 1)
                    findings.Add(place + " :: is not at the bottom right of its mirrored " + AuditName(block) + ", " + bounds + " in " + inner);
            }
            else if (Math.Abs(bounds.Left - inner.Left) > 1 || Math.Abs(bounds.Bottom - inner.Bottom) > 1)
                findings.Add(place + " :: is not at the bottom left of its " + AuditName(block) + ", " + bounds + " in " + inner);
            Covered(place, control, block, Point.Empty, bounds, findings);
            // The band above it, across the card: no line of text ends in it.
            var above = new Rectangle(inner.Left, bounds.Top - gap, inner.Width, gap);
            var crowding = new List<string>();
            Covered(place, control, block, Point.Empty, above, crowding);
            foreach (string line in crowding)
                findings.Add(line.Replace(" :: covers ", " :: has less than " + gap + " px above it to "));
        }

        private static void Covered(string place, Control pinnedControl, Control container, Point offset, Rectangle bounds,
                                    List<string> findings)
        {
            foreach (Control child in container.Controls)
            {
                if (child == pinnedControl || !OwnVisible(child)) continue;
                var at = new Point(offset.X + child.Left, offset.Y + child.Top);
                Rectangle text = TextBox(child, at);
                if (!text.IsEmpty && text.IntersectsWith(bounds))
                    findings.Add(place + " :: covers " + AuditName(child) + ", " + text + " under " + bounds);
                Covered(place, pinnedControl, child, at, bounds, findings);
            }
        }

        /// Where a label or a button draws its text, with its top left at `at`; empty for anything else. A
        /// label's text is measured as it wraps in the label and placed as the label aligns it, so a label
        /// stretched across a cell is held to its words and not to the cell.
        private static Rectangle TextBox(Control control, Point at)
        {
            if (string.IsNullOrEmpty(control.Text) || !(control is Label || control is ButtonBase)) return Rectangle.Empty;
            var bounds = new Rectangle(at, control.Size);
            var label = control as Label;
            if (label == null) return bounds;
            TextFormatFlags format = TextFormatFlags.WordBreak | TextFormatFlags.TextBoxControl;
            if (!label.UseMnemonic) format |= TextFormatFlags.NoPrefix;
            int room = Math.Max(1, label.ClientSize.Width - label.Padding.Horizontal);
            // In the lines it is drawn in (WrapLabel: Korean between its words).
            var wrap = label as WrapLabel;
            Size text = TextRenderer.MeasureText(wrap != null ? wrap.Lines(room) : label.Text, label.Font, new Size(room, int.MaxValue), format);
            int width = Math.Min(text.Width + label.Padding.Horizontal, bounds.Width);
            int height = Math.Min(text.Height + label.Padding.Vertical, bounds.Height);
            int x = bounds.X, y = bounds.Y;
            // v0.6.20: a mirrored label puts its words where Label mirrors them (Mirror).
            ContentAlignment align = Mirror.Align(Mirror.Of(label), label.TextAlign);
            if ((align & (ContentAlignment.TopCenter | ContentAlignment.MiddleCenter | ContentAlignment.BottomCenter)) != 0)
                x += (bounds.Width - width) / 2;
            else if ((align & (ContentAlignment.TopRight | ContentAlignment.MiddleRight | ContentAlignment.BottomRight)) != 0)
                x = bounds.Right - width;
            if ((align & (ContentAlignment.MiddleLeft | ContentAlignment.MiddleCenter | ContentAlignment.MiddleRight)) != 0)
                y += (bounds.Height - height) / 2;
            else if ((align & (ContentAlignment.BottomLeft | ContentAlignment.BottomCenter | ContentAlignment.BottomRight)) != 0)
                y = bounds.Bottom - height;
            return new Rectangle(x, y, width, height);
        }

        /// Whether a control itself is visible, whatever its parents are.
        private static bool OwnVisible(Control control)
        {
            return OwnState == null ? control.Visible : (bool)OwnState.Invoke(control, new object[] { 2 });
        }

        private static void Materialise(Control parent)
        {
            // v0.6.24: a dialog with its title row, as it is once its window is made (SoftDialog).
            var dialog = parent as SoftDialog;
            if (dialog != null) dialog.MakeTitle();
            foreach (Control child in parent.Controls)
            {
                if (!OwnVisible(child) || child.Handle == IntPtr.Zero) continue;
                Materialise(child);
            }
        }

        /// The pages that never scroll at the opening size: the Overview, which the window opens on, and
        /// the two lists, whose cards give way to the window's height instead of the page.
        private void AuditScrolling(string page, List<string> findings)
        {
            if (page != "overview" && page != "pending" && page != "history") return;
            Control built;
            var scroller = pages.TryGetValue(page, out built) ? built as SoftPage : null;
            if (scroller != null && scroller.Overflowing)
                findings.Add(page + " :: the page scrolls, " + scroller.Extent + " high in " + scroller.ClientSize.Height);
        }

        private void Walk(Control parent, string path, List<string> findings)
        {
            var scroller = parent as ScrollableControl;
            var page = parent as SoftPage;
            bool native = scroller != null && scroller.AutoScroll;
            // A list's clip is narrower than the list by the list's own scroll bar, on purpose (SoftListHost).
            bool scrolls = native || (page != null && page.Scrolls) || parent is ListClip;
            if (native && scroller.HorizontalScroll.Visible)
                findings.Add(path + " :: scrolls sideways, " + scroller.DisplayRectangle.Width + " wide in " + scroller.ClientSize.Width);
            foreach (Control child in parent.Controls)
            {
                if (!OwnVisible(child)) continue;
                string place = path + "/" + AuditName(child);
                if (!scrolls && parent != this)
                {
                    Size client = parent.ClientSize;
                    if (child.Left < 0 || child.Top < 0 || child.Right > client.Width || child.Bottom > client.Height)
                        findings.Add(place + " :: is cut off, " + child.Bounds + " in " + client);
                }
                else if (page != null && page.Scrolls)
                {
                    // Up and down it scrolls; sideways it must hold what it holds, clear of the bar.
                    Rectangle room = page.DisplayRectangle;
                    if (child.Left < room.Left || child.Right > room.Right)
                        findings.Add(place + " :: reaches past the side of its page, " + child.Bounds + " in " + room);
                }
                var combo = child as SoftCombo;
                if (combo != null && combo.Height != SoftCombo.FieldHeight)
                    findings.Add(place + " :: is " + combo.Height + " high, not a field's " + SoftCombo.FieldHeight);
                string fit = Fits(child, scrolls);
                if (fit != null) findings.Add(place + " :: " + fit);
                string band = EmptyBand(child);
                if (band != null) findings.Add(place + " :: " + band);
                Walk(child, place, findings);
            }
        }

        /// v0.6.19: a row of controls that sizes itself (an AutoSize FlowLayoutPanel - SoftFlow) taller than what it holds,
        /// or null. Its preferred height is worked out at a width of its own choosing, and a row that wraps there and not
        /// at the width it is given keeps the wrapped height: an empty band under its last control (beta.2's early_reset
        /// line on Pending stood over one, 2026-10-24). Nothing laid out by itself is taller than its content.
        internal static string EmptyBand(Control c)
        {
            var flow = c as FlowLayoutPanel;
            if (flow == null || !flow.AutoSize || flow.Dock == DockStyle.Fill || flow.Height <= 0) return null;
            int bottom = flow.Padding.Top;
            foreach (Control child in flow.Controls)
                if (OwnVisible(child)) bottom = Math.Max(bottom, child.Bottom + child.Margin.Bottom);
            int needs = bottom + flow.Padding.Bottom;
            return flow.Height > needs + Soft.Px(1)
                ? "is " + flow.Height + " high where what it holds needs " + needs + ": an empty band of " + (flow.Height - needs) + " px"
                : null;
        }

        /// What a control needs and does not have, or null.
        private static string Fits(Control c, bool inScroller)
        {
            if (c.Width <= 0 || c.Height <= 0) return null;
            if (c is HaloDot)
                return 2 * HaloDot.Extent > Math.Min(c.Width, c.Height)
                     ? "is " + c.Size + ", too small for a glow " + 2 * HaloDot.Extent + " across" : null;
            var card = c as ChoiceCard;
            if (card != null) return Needs(card.HeightFor(c.Width), c.Height);
            var quote = c as SoftQuote;
            if (quote != null) return Needs(quote.GetPreferredSize(new Size(c.Width, 0)).Height, c.Height);
            // A callout (v0.6.10): as tall as its notice wraps to at its width, with room for its longest word.
            var callout = c as SoftCallout;
            if (callout != null) return callout.Fits();
            var gates = c as GateList;
            if (gates != null) return inScroller ? null : Needs(gates.GetPreferredSize(new Size(c.Width, 0)).Height, c.Height);
            var list = c as ListView;
            if (list != null) return ColumnsFit(list);
            if (string.IsNullOrEmpty(c.Text) || c is TextBoxBase || c is ComboBox || c is UpDownBase) return null;
            var label = c as Label;
            if (label != null)
            {
                if (label.AutoSize)
                {
                    // A label stretched across its cell wraps at the cell's width; any other keeps
                    // the size it asks for.
                    bool stretched = label.Dock != DockStyle.None ||
                                     (label.Anchor & (AnchorStyles.Left | AnchorStyles.Right)) == (AnchorStyles.Left | AnchorStyles.Right);
                    Size wanted = label.GetPreferredSize(stretched ? new Size(label.Width, 0) : Size.Empty);
                    if (wanted.Height > label.Height) return "needs " + wanted.Height + " high, has " + label.Height;
                    if (wanted.Width > label.Width + 1) return "needs " + wanted.Width + " wide, has " + label.Width;
                    return null;
                }
                Size line = TextRenderer.MeasureText(label.Text, label.Font, new Size(int.MaxValue, int.MaxValue), TextFormatFlags.SingleLine);
                if (line.Height > label.ClientSize.Height) return "needs " + line.Height + " high, has " + label.ClientSize.Height;
                // One that ends in an ellipsis narrows by design; one that does not is cut.
                if (!label.AutoEllipsis && line.Width > label.ClientSize.Width) return "needs " + line.Width + " wide, has " + label.ClientSize.Width;
                return null;
            }
            Size text = TextRenderer.MeasureText(c.Text, c.Font, new Size(int.MaxValue, int.MaxValue), TextFormatFlags.SingleLine);
            var nav = c as NavButton;
            if (nav != null) return Inside(text, nav.TextBounds.Size);
            if (c is SoftButton) return Inside(text, c.ClientSize);
            var check = c as SoftCheck;
            if (check != null)
            {
                // One that wraps (Wraps) needs the lines it takes in the width it has; any other, its one line.
                Size wanted = check.GetPreferredSize(check.Wraps ? new Size(c.Width, 0) : Size.Empty);
                return wanted.Width > c.Width || wanted.Height > c.Height ? "needs " + wanted + ", has " + c.Size : null;
            }
            return null;
        }

        private static string Needs(int height, int has)
        {
            return height > has ? "needs " + height + " high, has " + has : null;
        }

        private static string Inside(Size text, Size room)
        {
            if (text.Height > room.Height) return "text needs " + text.Height + " high, has " + room.Height;
            return text.Width > room.Width ? "text needs " + text.Width + " wide, has " + room.Width : null;
        }

        /// The first place in each audited list's name (pending, history, timeline, logs, versions) whose list stood on a card
        /// on a ground, `;` after each - so that a quiet report is known to have looked at the dialogs' lists.
        internal static string AuditedCards = "";

        /// Why `list` is not on a card on a ground, as History's is (ListCard) - null where it is: its soft list host sits in a
        /// SoftCard, the card in a ground (ISoftGround), and no plain Panel stands anywhere between that ground and the form.
        internal static string ListOffCard(ListView list)
        {
            if (list == null) return "there is no list";
            // The list stands in the host's clip (SoftListHost).
            Control inside = list.Parent;
            if (inside != null && !(inside is SoftListHost)) inside = inside.Parent;
            var host = inside as SoftListHost;
            if (host == null) return "its parent is not the soft list host";
            var card = host.Parent as SoftCard;
            if (card == null) return "its host is not on a SoftCard";
            if (!(card.Parent is ISoftGround)) return "its card does not stand on a ground";
            // A page is the ground its cards stand on (SoftPage); a dialog's list has its form to reach, by grounds alone.
            for (Control each = card.Parent; each != null && !(each is SoftPage); each = each.Parent)
                if (each.GetType() == typeof(Panel)) return "a plain Panel stands between its card and the dialog";
            return null;
        }

        /// How many lists the last LayoutAudit held to their width (AuditLists, AuditTimeline), so that a quiet report is
        /// known to have looked at them.
        internal static int AuditedLists;

        /// The list on `page` - Pending's or History's - whose columns are wider than it is at the opening size, where
        /// they share its width (FitColumns): v0.6.4's white bar under the Pending list.
        private void AuditLists(string where, List<string> findings)
        {
            ListView list = where.StartsWith("pending", StringComparison.Ordinal) ? pendingList
                          : where.StartsWith("history", StringComparison.Ordinal) ? historyList : null;
            if (list == null || !Showing(list)) return;
            AuditList(where + "/" + AuditName(list), list, findings);
        }

        /// A list whose columns are wider than it is, which is what makes Windows show its horizontal bar - under the
        /// clip, with the soft one drawn in its place (SoftListHost). Measured rather than read from the list's style:
        /// the list takes its bar away only once the window has had its messages, a list that has just grown its
        /// vertical bar is set right by its host after one (SoftListHost.Sync), and the audit never pumps them - pumped,
        /// they gave the window it measures the size of the screen the audit runs on.
        private static void AuditList(string place, ListView list, List<string> findings)
        {
            AuditedLists++;
            // v0.6.20: and on History's card, standing on a ground, as every list here is (ListCard, DialogListCard).
            string off = ListOffCard(list);
            if (off != null) findings.Add(place + " :: its list is not on a card: " + off);
            else AuditedCards += place.Split('/')[0] + ";";
            int total = 0;
            foreach (ColumnHeader column in list.Columns) total += column.Width;
            if (total > list.ClientSize.Width)
                findings.Add(place + " :: scrolls sideways at the opening size, its columns " + total + " wide in " + list.ClientSize.Width);
        }

        /// The Timeline dialog's list, built for the reply's first waiting recovery and a history of events with long
        /// words, laid out at the dialog's opening size and never shown (AuditList).
        private void AuditTimeline(Dictionary<string, object> snapshot, List<string> findings)
        {
            var rows = snapshot == null ? null : snapshot.ContainsKey("pending") ? snapshot["pending"] as List<object> : null;
            var row = rows != null && rows.Count > 0 ? rows[0] as Dictionary<string, object> : null;
            if (row == null) row = new Dictionary<string, object>();
            var events = new List<object>();
            string[] codes = { "detected", "state", "claim", "submitted", "correlated", "retry_now", "release_claim",
                               "continuation_after_user_turn", "dispatched_while_paused", "state" };
            string[] states = { "waiting_reset", "scheduled", "submission_claimed", "submitted", "turn_running", "scheduled",
                                "outcome_unverified", "no_progress", "submission_unknown", "recovered" };
            double at = 1.8e9;
            for (int i = 0; i < codes.Length; i++)
            {
                var entry = new Dictionary<string, object>();
                entry["at"] = at + 3600.0 * i;
                entry["code"] = codes[i];
                entry["to_code"] = states[i];
                events.Add(entry);
            }
            using (Form dialog = BuildTimeline(row, events, null))
            {
                dialog.TopLevel = false;
                Materialise(dialog);
                dialog.PerformLayout();
                if (timelineList != null) AuditList("timeline/" + AuditName(timelineList), timelineList, findings);
                AuditSpoken("timeline", dialog, findings);
                AuditTitleRow("timeline", dialog, findings);
                AuditDialogCard("timeline", dialog, findings);
            }
        }

        /// The Log dialog's list (v0.6.11), filled with lines of the lengths the log writes and laid out at the dialog's
        /// opening size, never shown (AuditList).
        private void AuditLogs(List<string> findings)
        {
            var lines = new List<object>();
            string[] texts = { "thread 00000000-0000-4000-8000-00000000de30: waiting for reset",
                               "thread 00000000-0000-4000-8000-00000000de30: observe only: every other check passed; a continuation would have been sent now, and none was",
                               "auto-resume is enabled" };
            foreach (string text in texts)
            {
                var line = new Dictionary<string, object>();
                line["at"] = "2026-09-27 14:02:00";
                line["text"] = text;
                lines.Add(line);
            }
            var result = new Dictionary<string, object>();
            result["lines"] = lines;
            result["matched"] = (double)lines.Count;
            using (Form dialog = BuildLogs())
            {
                dialog.TopLevel = false;
                Materialise(dialog);
                dialog.PerformLayout();
                if (logsList != null)
                {
                    ShowLogLines(logsList, new Label(), result, false);
                    AuditList("logs/" + AuditName(logsList), logsList, findings);
                }
                AuditSpoken("logs", dialog, findings);
                AuditTitleRow("logs", dialog, findings);
                AuditDialogCard("logs", dialog, findings);
            }
            // v0.6.16-beta.3: the check of why a failure was not taken up, as it stands before its answer.
            using (Form dialog = BuildDetectionCheck())
            {
                dialog.TopLevel = false;
                Materialise(dialog);
                dialog.PerformLayout();
                AuditSpoken("detection_check", dialog, findings);
                AuditTitleRow("detection_check", dialog, findings);
                AuditDialogCard("detection_check", dialog, findings);
            }
            // v0.6.19: this PC's own compatibility report, as it stands before its answer.
            using (Form dialog = BuildOwnReport())
            {
                dialog.TopLevel = false;
                Materialise(dialog);
                dialog.PerformLayout();
                AuditSpoken("own_report", dialog, findings);
                AuditTitleRow("own_report", dialog, findings);
                AuditDialogCard("own_report", dialog, findings);
            }
        }

        /// A -Versions answer with every kind of row and the longest words a row says: what the audit fills Install
        /// another version... with, through the parser the listing's answer goes through (VersionsLines).
        internal const string AuditedVersions =
            "version: 0.6.13 standard offered newer,release,kept,latest\n" +
            "version: 0.6.13 advanced offered newer,release,kept,latest,edition\n" +
            "version: 0.6.12-beta.2 standard refused not-offered\n" +
            "version: 0.6.12-beta standard installed -\n" +
            "version: 0.6.12-beta advanced offered same,prerelease,kept,edition\n" +
            "version: 0.6.11-beta.2 standard refused older-prerelease\n" +
            "version: 0.6.11 standard offered older,release,kept\n" +
            "version: 0.6.11-alpha advanced offered older,prerelease,convert3,edition,advanced-off\n" +
            "version: 0.6.10 standard offered older,release,convert3\n" +
            "version: 0.6.6-alpha standard refused no-archive\n" +
            "version: 0.6.5 standard refused no-checksum\n" +
            "version: 0.6.4 standard refused managed-policy\n" +
            "version: 0.6.2 advanced refused edition-first\n" +
            "versions: listed 0.6.12-beta standard 0.6.13 v0.6.2 v0.6.11-alpha\n";

        /// Install another version...'s dialog (v0.6.12), built by BuildVersions alone - which starts nothing - and filled
        /// through ShowVersionRows with AuditedVersions, at its opening size and never shown (AuditList).
        private void AuditVersions(List<string> findings)
        {
            List<string[]> rows;
            string[] listed;
            string state = VersionsLines(AuditedVersions, 0, out rows, out listed);
            if (state != "listed") findings.Add("versions :: the audit's own answer reads as " + state);
            using (Form dialog = BuildVersions())
            {
                dialog.TopLevel = false;
                Materialise(dialog);
                dialog.PerformLayout();
                ShowVersionRows(state, rows, listed);
                if (versionsList != null) AuditList("versions/" + AuditName(versionsList), versionsList, findings);
                AuditSpoken("versions", dialog, findings);
                AuditTitleRow("versions", dialog, findings);
                AuditDialogCard("versions", dialog, findings);
            }
        }

        /// The dialog of a conversation's own message (v0.6.11), built with a message in it at its opening size and
        /// never shown: its text box, its count and its Preview have to fit the dialog in every language.
        private void AuditConversationMessage(Dictionary<string, object> snapshot, List<string> findings)
        {
            var rows = snapshot == null ? null : snapshot.ContainsKey("pending") ? snapshot["pending"] as List<object> : null;
            var row = rows != null && rows.Count > 0 ? rows[0] as Dictionary<string, object> : null;
            if (row == null) return;
            using (Form dialog = BuildConversationMessage(row, "Carry on with the plan, please. {reason}"))
            {
                dialog.TopLevel = false;
                Materialise(dialog);
                dialog.PerformLayout();
                // Unless the screen this runs on is smaller than the dialog, which Windows then makes smaller than it was
                // laid out for (HeldByScreen): the window opens only at a text size whose dialogs its screen holds
                // (TextScale.Fitting). v0.6.24: its title's strip is in the dialog now, as large as the text, where
                // Windows' caption was outside it - so in a dialog held to a small screen (200% at the largest text size
                // on 1024 by 768) the text box is left less than a line: what is cut off there is the screen's, and no
                // whole line is asked in it, as in the Settings page's own-value dialogs (AuditOwnDialog).
                bool whole = !HeldByScreen(dialog);
                if (whole && conversationArea != null && conversationArea.Right > dialog.ClientSize.Width)
                    findings.Add("conversation message :: its text box reaches past the dialog, " + conversationArea.Right +
                                 " in " + dialog.ClientSize.Width);
                AuditLines = whole;
                try
                {
                    AuditSpoken("conversation message", dialog, findings);
                    AuditTitleRow("conversation message", dialog, findings);
                    AuditDialogCard("conversation message", dialog, findings);
                }
                finally
                {
                    AuditLines = true;
                }
            }
        }

        /// The dialog of a waiting task's words for this time (v0.6.16-beta.3), built with words in it at its opening size
        /// and never shown: its text box, its count and its Preview have to fit the dialog in every language.
        private void AuditOnceWords(Dictionary<string, object> snapshot, List<string> findings)
        {
            var rows = snapshot == null ? null : snapshot.ContainsKey("pending") ? snapshot["pending"] as List<object> : null;
            var row = rows != null && rows.Count > 0 ? rows[0] as Dictionary<string, object> : null;
            if (row == null) return;
            using (Form dialog = BuildOnceWords(row, "Then run the tests, please. {reason}"))
            {
                dialog.TopLevel = false;
                Materialise(dialog);
                dialog.PerformLayout();
                // Unless the screen this runs on is smaller than the dialog, which Windows then makes smaller than it was
                // laid out for (HeldByScreen): the window opens only at a text size whose dialogs its screen holds
                // (TextScale.Fitting). v0.6.24: its title's strip is in the dialog now, as large as the text, where
                // Windows' caption was outside it - so in a dialog held to a small screen (200% at the largest text size
                // on 1024 by 768) the text box is left less than a line: what is cut off there is the screen's, and no
                // whole line is asked in it, as in the Settings page's own-value dialogs (AuditOwnDialog).
                bool whole = !HeldByScreen(dialog);
                if (whole && onceWordsArea != null && onceWordsArea.Right > dialog.ClientSize.Width)
                    findings.Add("words for this time :: its text box reaches past the dialog, " + onceWordsArea.Right +
                                 " in " + dialog.ClientSize.Width);
                AuditLines = whole;
                try
                {
                    AuditSpoken("words for this time", dialog, findings);
                    AuditTitleRow("words for this time", dialog, findings);
                    AuditDialogCard("words for this time", dialog, findings);
                }
                finally
                {
                    AuditLines = true;
                }
            }
        }

        /// The Custom period dialog (v0.6.27), built at its opening size and never shown: nothing cut off, every input named,
        /// each choice's words on one line and every drop-down wide enough for its widest choice - as it opens, and with the
        /// refusal said, which moves nothing. And the date drop-down itself, wide enough for every period it can say.
        private void AuditHistoryPeriod(List<string> findings)
        {
            const string where = "custom period";
            AuditChoiceWidth("history filters", historyByDate, findings);
            if (historyByDate != null && historyByDate.Width < WidestHistoryPeriod())
                findings.Add("history filters :: the date drop-down is " + historyByDate.Width + " wide, its widest period needs " +
                             WidestHistoryPeriod());
            // The filters and Clear filters on one line of the page at the window's opening size, as before the period was there.
            int across = 0;
            Control row = historyByDate == null ? null : historyByDate.Parent;
            if (row != null) foreach (Control child in row.Controls) across += child.Width + child.Margin.Horizontal;
            if (row != null && row.ClientSize.Width >= Px(900) && across > row.ClientSize.Width)
                findings.Add("history filters :: need " + across + " on one line, the page gives " + row.ClientSize.Width);
            using (Form dialog = BuildHistoryPeriod())
            {
                dialog.TopLevel = false;
                Materialise(dialog);
                // Unless the screen this runs on is smaller than the dialog, which Windows then makes smaller than it was
                // laid out for, as in the other dialogs (HeldByScreen).
                bool whole = !HeldByScreen(dialog);
                dialog.PerformLayout();
                if (whole)
                {
                    Walk(dialog, where, findings);
                    Rectangle quiet = InDialog(historyPeriodApply, dialog);
                    historyPeriodRange.Checked = true;
                    historyPeriodFirst.SelectedIndex = historyPeriodFirst.Items.Count - 1;
                    historyPeriodLast.SelectedIndex = 0;
                    dialog.PerformLayout();
                    if (historyPeriodRefused.Text == "" || historyPeriodApply.Enabled)
                        findings.Add(where + " :: a first day after the last is not refused");
                    Walk(dialog, where + " refused", findings);
                    if (InDialog(historyPeriodApply, dialog) != quiet)
                        findings.Add(where + " :: the refusal moves its buttons from " + quiet + " to " + InDialog(historyPeriodApply, dialog));
                    foreach (SoftCombo combo in new[] { historyPeriodUnit, historyPeriodFirst, historyPeriodLast })
                        AuditChoiceWidth(where, combo, findings);
                    foreach (ChoiceCard card in new[] { historyPeriodSpan, historyPeriodRange })
                        if (card.Height > card.HeightFor(Px(4000)))
                            findings.Add(where + " :: " + AuditName(card) + " wraps, " + card.Height + " high");
                }
                AuditLines = whole;
                try
                {
                    AuditSpoken(where, dialog, findings);
                    AuditTitleRow(where, dialog, findings);
                    AuditDialogCard(where, dialog, findings);
                }
                finally
                {
                    AuditLines = true;
                }
            }
        }

        /// A drop-down narrower than its widest choice, which it would end in an ellipsis.
        private void AuditChoiceWidth(string where, SoftCombo combo, List<string> findings)
        {
            if (combo != null && combo.Width < WidestChoice(combo))
                findings.Add(where + "/" + combo.AccessibleName + " :: is " + combo.Width + " wide, its widest choice needs " + WidestChoice(combo));
        }

        /// A dashboard reply with no waiting and no finished recoveries in it.
        /// `reply` with its watcher stopped two days ago, `ended` as control/watcher.how_it_ended says it.
        private static Dictionary<string, object> WithStoppedWatcher(Dictionary<string, object> reply, string ended)
        {
            var stopped = new Dictionary<string, object>(reply);
            var status = new Dictionary<string, object>(Map(reply, "status") ?? new Dictionary<string, object>());
            var watcher = new Dictionary<string, object>(Map(status, "watcher") ?? new Dictionary<string, object>());
            watcher["running"] = false;
            watcher["ended"] = ended;
            watcher["ended_at"] = Now() - 2 * 86400.0;
            status["watcher"] = watcher;
            status["watcher_running"] = false;
            stopped["status"] = status;
            return stopped;
        }

        /// How many pages the last LayoutAudit laid out with Codex changed (AuditCodexChanged), so that a quiet report is
        /// known to have looked at its words: the Overview, Pending and Diagnostics.
        internal static int AuditedCodexChanged;

        /// v0.6.26 (fourth-round design lead): the pages whose words say Codex changed - the Right now line
        /// (overlay.codex_changed, the longest of its words in most languages: de 76 characters), the Pending rows'
        /// overlay and Diagnostics' callout of up to four lines (CodexNote) - laid out from a reply whose watcher's judge
        /// says the most it says (WithCodexChanged), each audited as every page is.
        ///
        /// Two of them a page's own walk cannot judge, so they are measured here: the header's facts end in an ellipsis
        /// by design (AutoEllipsis), and these must be said whole - a person who reads only "Codex changed; recovery..."
        /// is not told why nothing is recovered; and the callout is a label held to a width, which clips a word longer than
        /// that width without growing (Fits measures it within its MaximumSize).
        private void AuditCodexChanged(Dictionary<string, object> snapshot, List<string> findings)
        {
            AuditedCodexChanged = 0;
            // The counts the other audits keep of what they looked at stay theirs: these pages are looked at again here.
            int hero = AuditedHero, lists = AuditedLists, shortest = AuditedShortest, alike = AuditedAlike, wraps = AuditedWraps,
                band = AuditedBand;
            string cards = AuditedCards;
            ApplySnapshot(WithCodexChanged(snapshot));
            foreach (string page in new[] { "overview", "pending", "diagnostics" })
            {
                ShowPage(page);
                string where = page + " with Codex changed";
                Audit(where, findings);
                if (page == "overview")
                {
                    AuditRows(where, true, findings);
                    AuditNames(where, findings);
                    AuditHero(where, findings);
                    string word = S("overlay.codex_changed", "Codex changed; recovery cannot work here");
                    string facts = heroDetail ?? "";
                    int needs = TextRenderer.MeasureText(facts, detail.Font, new Size(int.MaxValue, int.MaxValue),
                                                         TextFormatFlags.SingleLine).Width;
                    if (facts.IndexOf(word, StringComparison.Ordinal) < 0)
                        findings.Add(where + "/header :: its facts do not say " + word);
                    else if (needs > detail.ClientSize.Width)
                        findings.Add(where + "/header :: its facts end in an ellipsis, needing " + needs + " wide, with " +
                                     detail.ClientSize.Width);
                }
                if (page == "pending") AuditLists(where, findings);
                if (page == "diagnostics")
                {
                    string note = diagCodexNote.Text ?? "";
                    if (note.Length == 0 || !OwnVisible(diagCodexNote))
                        findings.Add(where + "/" + AuditName(diagCodexNote) + " :: says nothing");
                    foreach (string piece in Unbroken(note))
                    {
                        int wide = TextRenderer.MeasureText(piece, diagCodexNote.Font, new Size(int.MaxValue, int.MaxValue),
                                                            TextFormatFlags.SingleLine).Width;
                        if (wide > diagCodexNote.ClientSize.Width)
                        {
                            findings.Add(where + "/" + AuditName(diagCodexNote) + " :: a word needs " + wide + " wide, has " +
                                         diagCodexNote.ClientSize.Width);
                            break;
                        }
                    }
                }
                AuditedCodexChanged++;
            }
            AuditedHero = hero;
            AuditedLists = lists;
            AuditedShortest = shortest;
            AuditedAlike = alike;
            AuditedWraps = wraps;
            AuditedBand = band;
            AuditedCards = cards;
        }

        /// The runs of `text` a line cannot break inside: between spaces and line ends, and never across a character of a
        /// script written without spaces between its words (CJK, kana, full-width forms, Thai), where Windows breaks a line
        /// at any character or by its own dictionary.
        internal static List<string> Unbroken(string text)
        {
            var runs = new List<string>();
            var run = new StringBuilder();
            foreach (char c in text ?? "")
            {
                bool space = c == ' ' || c == '\r' || c == '\n';
                bool unspaced = (c >= '฀' && c <= '๿') || (c >= '　' && c <= '鿿') ||
                                (c >= '豈' && c <= '﫿') || (c >= '＀' && c <= '￯');
                if (space || unspaced)
                {
                    if (run.Length > 0) runs.Add(run.ToString());
                    run.Length = 0;
                    if (unspaced) runs.Add(c.ToString());
                }
                else run.Append(c);
            }
            if (run.Length > 0) runs.Add(run.ToString());
            return runs;
        }

        /// The same pages with Codex changed alone, for tests/test_gui_layout_codex_changed.py: the window built as
        /// LayoutAudit builds it, at `scale`, in `stringsJson`'s language, from `snapshotJson`, and nothing else laid out.
        internal static string CodexChangedAudit(string stringsJson, string snapshotJson, double scale)
        {
            var findings = new List<string>();
            AuditedCodexChanged = 0;
            System.Reflection.FieldInfo fallback = typeof(Control).GetField("defaultFont",
                System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Static);
            Font defaultBefore = Control.DefaultFont;
            Font baseBefore = Soft.BaseFont;
            try
            {
                dpiScale = scale;
                float factor = (float)(scale / SystemScale);
                Font box = SystemFonts.MessageBoxFont;
                var windowFont = new Font(box.FontFamily, box.SizeInPoints * factor, box.Style, GraphicsUnit.Point);
                if (fallback != null)
                    fallback.SetValue(null, new Font(defaultBefore.FontFamily, defaultBefore.SizeInPoints * factor,
                                                     defaultBefore.Style, GraphicsUnit.Point));
                var catalog = Json.Parse(stringsJson) as Dictionary<string, object>;
                var snapshot = Json.Parse(snapshotJson) as Dictionary<string, object>;
                string nowhere = Path.Combine(Path.GetTempPath(), "codex-auto-resume-layout-audit-" + Guid.NewGuid().ToString("N"));
                using (var form = new SettingsForm(new PersistentBridge(nowhere, new Bridge(nowhere)), catalog, windowFont))
                {
                    form.auditing = true;
                    form.TopLevel = false;
                    form.MinimumSize = Size.Empty;
                    form.ClientSize = form.OpeningClient;
                    if (snapshot != null) form.AuditCodexChanged(snapshot, findings);
                }
            }
            finally
            {
                dpiScale = SystemScale;
                if (fallback != null) fallback.SetValue(null, defaultBefore);
                Soft.BaseFont = baseBefore;
            }
            return string.Join("\n", findings.ToArray());
        }

        /// The reply with the watcher's own judge (domain/public.py self_check) at its fullest: the rule whose words are
        /// the longest in this language, an error code longer than any Codex has named (failures.py's longest is 30
        /// letters) seen a million times less one, and the two versions at the longest the judge names one (VERSION_MAX) -
        /// and every waiting record held for it (the overlay).
        private Dictionary<string, object> WithCodexChanged(Dictionary<string, object> reply)
        {
            string longest = null;
            int widest = -1;
            foreach (string word in new[] { "recovery_blocked:held_elsewhere", "recovery_blocked:locks_unread",
                                            "recovery_blocked:stale_database", "recovery_blocked:usage_protocol",
                                            "detection_blocked:history_unreadable", "detection_blocked:engine_missing" })
            {
                var probe = new Dictionary<string, object>
                    { { "self_check", new Dictionary<string, object> { { "blocked", word } } } };
                int width = TextRenderer.MeasureText(CodexNote(probe), Font).Width;
                if (width > widest) { widest = width; longest = word; }
            }
            var changed = new Dictionary<string, object>(reply);
            var status = new Dictionary<string, object>(Map(reply, "status") ?? new Dictionary<string, object>());
            var watcher = new Dictionary<string, object>(Map(status, "watcher") ?? new Dictionary<string, object>());
            watcher["self_check"] = new Dictionary<string, object>
            {
                { "blocked", longest },
                { "unknown_error", new Dictionary<string, object> { { "code", "responseStreamConnectionFailedOnRetry" }, { "count", 999999.0 } } },
                // v0.6.27 beta.2 (NU5): the label's line at its fullest - the bridge says it in the language, so the audit
                // stands a sentence of the longest sort in for it: the word at its longest, the count a million less one,
                // and a pointer's worth of words after it.
                { "unknown_label", new Dictionary<string, object> { { "text",
                    "Codex marks some of your conversations in a way this version does not know: thread_source aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa (999999 in the last day). They are not recovered. To take them up, turn on the setting that names every conversation but the ones Codex makes for itself, which has a long name in some languages." } } },
                { "layout_untested", "0.167.0-alpha.123456789.98765432" },
                { "updated_from", "0.6.26-beta.12345678901234567890" },
            };
            status["watcher"] = watcher;
            changed["status"] = status;
            var pending = new List<object>();
            foreach (object entry in Items(reply, "pending") ?? new List<object>())
            {
                var row = entry as Dictionary<string, object>;
                if (row == null) { pending.Add(entry); continue; }
                var held = new Dictionary<string, object>(row);
                var overlays = new List<object>(Items(row, "overlays") ?? new List<object>());
                overlays.Add("codex_changed");
                held["overlays"] = overlays;
                pending.Add(held);
            }
            changed["pending"] = pending;
            return changed;
        }

        private static Dictionary<string, object> WithoutRows(Dictionary<string, object> reply)
        {
            var empty = new Dictionary<string, object>(reply);
            empty["pending"] = new List<object>();
            empty["history"] = new List<object>();
            return empty;
        }

        /// A list's columns within its width, each heading whole in its column.
        private static string ColumnsFit(ListView list)
        {
            int total = 0;
            var cut = new List<string>();
            foreach (ColumnHeader column in list.Columns)
            {
                total += column.Width;
                // DrawHeader's inset: 10 before the heading, 4 after it.
                int room = column.Width - Soft.Px(14);
                int needed = TextRenderer.MeasureText(column.Text, list.Font, new Size(int.MaxValue, int.MaxValue), TextFormatFlags.SingleLine).Width;
                if (needed > room) cut.Add("'" + column.Text + "' needs " + needed + ", has " + room);
            }
            if (total > list.ClientSize.Width) return "columns are " + total + " wide in " + list.ClientSize.Width;
            return cut.Count == 0 ? null : "column headings cut: " + string.Join("; ", cut.ToArray()) + " (columns " + total + " wide in " +
                                           list.ClientSize.Width + ")";
        }

        /// How many controls the last LayoutAudit asked a screen reader's name of (AuditSpoken), so that a quiet report is
        /// known to have asked.
        internal static int AuditedSpoken;

        /// Whether AuditSpoken holds every text box it passes to a whole line (AuditTextLine). Off only while a dialog that
        /// Windows has made smaller than it was laid out for - one larger than SystemInformation.MaxWindowTrackSize, on a
        /// small screen (HeldByScreen) - is asked its names (SettingsForm.AuditOwnValues, and from v0.6.24 the
        /// conversation's message and the words for this time): what is cut off there is the screen's clamp, not the
        /// layout, the reason the rest of that dialog's layout is not walked either, and the window never opens at that
        /// text size on that screen (TextScale.Fitting).
        internal static bool AuditLines = true;

        /// Whether Windows has made `dialog` smaller than it was laid out for: no form is larger than the largest window the
        /// screen allows (SystemInformation.MaxWindowTrackSize), so on a screen too small for it - 200% at the largest text
        /// size on a screen 1024 wide - it is held to that. The window opens only at a text size whose dialogs its screen
        /// holds (TextScale.Fitting), so no person meets such a dialog: the audit leaves its layout alone.
        internal static bool HeldByScreen(Form dialog)
        {
            Size most = SystemInformation.MaxWindowTrackSize;
            return dialog.Width >= most.Width || dialog.Height >= most.Height;
        }

        /// v0.6.11: every control in `parent` that is showing, that a person can act on (Actionable), and that a screen
        /// reader would announce with no name - the name it is given (AccessibleName), or else the one Windows makes of
        /// it: its text, or for a text box or a number the words before it (SpokenName). Run in every language the audit
        /// runs in, so a control named by a word some catalog lacks is found in that language.
        internal static void AuditSpoken(string where, Control parent, List<string> findings)
        {
            // v0.6.20: and where everything it walks stands, while MirrorAudit is recording (MirrorRecord) - once, from the top.
            if (mirrored != null && spokenDepth == 0) MirrorRecord(where, parent);
            spokenDepth++;
            try
            {
                foreach (Control child in parent.Controls)
                {
                    if (!OwnVisible(child)) continue;
                    if (AuditLines) AuditTextLine(where, child, findings);
                    if (Actionable(child))
                    {
                        AuditedSpoken++;
                        if (SpokenName(child).Trim().Length == 0)
                            findings.Add(where + "/" + AuditName(child) + " :: has no name a screen reader can say");
                    }
                    AuditSpoken(where, child, findings);
                }
            }
            finally { spokenDepth--; }
        }

        // ------------------------------------------------------------------ the window mirrored (v0.6.20)
        // How deep AuditSpoken is in its own walk, and what MirrorAudit is recording: for each control every page, Settings
        // section and dialog shows, by where it was audited and its place among its parents' controls, its bounds and its
        // parent's width. Null while nothing records.
        private static int spokenDepth;
        private static Dictionary<string, int[]> mirrored;
        private static List<string> mirroredOrder;

        /// How many controls the last MirrorAudit compared, so that a quiet report is known to have looked.
        internal static int AuditedMirror;

        /// Every place where the window laid out right to left is not the window laid out left to right, mirrored: at
        /// `scale`, in the language of `stringsJson` (one written right to left), one line each, and "" when there is none.
        ///
        /// The window is laid out twice by LayoutAudit, every page, Settings section and dialog it builds: once as if its
        /// language were written left to right (Mirror.Never) and once as it is. Each control the screen-reader walk
        /// reaches (AuditSpoken) must stand, the second time, where the first had it mirrored across its parent - as far
        /// from the right as it stood from the left, within a pixel - as tall and as wide, and in the same parent. What a
        /// list's clip holds is the list itself, which Windows does not mirror (SoftListHost): its columns' order is
        /// checked instead - the first at the right. And in every row of buttons that flows from the right, its first
        /// button - the primary action, or Close beside it - stands at its left.
        internal static string MirrorAudit(string schemaJson, string settingsJson, string stringsJson, string snapshotJson, double scale)
        {
            return MirrorCompare(delegate { return LayoutAudit(schemaJson, settingsJson, stringsJson, snapshotJson, scale); });
        }

        /// The comparison itself, of whatever `audit` lays out - a layout audit, which builds its window from the strings
        /// it is given, so twice: once with every language taken as written left to right, once as it is. The advanced
        /// edition's page is compared by it too (AdvancedMirrorAudit).
        internal static string MirrorCompare(Func<string> audit)
        {
            var findings = new List<string>();
            AuditedMirror = 0;
            Dictionary<string, int[]> across, back;
            List<string> order;
            bool never = Mirror.Never;
            double held = Mirror.HeldNow;
            try
            {
                // One moment for both layouts (Mirror.HeldNow).
                Mirror.HeldNow = (DateTime.UtcNow - new DateTime(1970, 1, 1, 0, 0, 0, DateTimeKind.Utc)).TotalSeconds;
                Mirror.Never = true;
                mirrored = new Dictionary<string, int[]>();
                mirroredOrder = new List<string>();
                audit();
                across = mirrored;
                order = mirroredOrder;
                Mirror.Never = false;
                mirrored = new Dictionary<string, int[]>();
                mirroredOrder = new List<string>();
                string report = audit();
                back = mirrored;
                if (!Mirror.Window) findings.Add("the language is not written right to left: nothing was mirrored");
                if (report.Length > 0) findings.Add("laid out right to left, the layout audit reports: " + report.Replace("\n", " | "));
            }
            finally
            {
                Mirror.Never = never;
                Mirror.HeldNow = held;
                mirrored = null;
                mirroredOrder = null;
            }
            // What shows only right to left is not the left-to-right window mirrored either.
            foreach (string key in back.Keys)
                if (!across.ContainsKey(key)) findings.Add(key + " :: shows only right to left, at " + Box(back[key]));
            foreach (string key in order)
            {
                int[] ltr = across[key], rtl;
                if (!back.TryGetValue(key, out rtl))
                {
                    findings.Add(key + " :: is not there right to left");
                    continue;
                }
                AuditedMirror++;
                if (rtl[5] != 0)
                {
                    // A list: its first column at the right, every other in the order before it.
                    if (rtl[6] == 0) findings.Add(key + " :: its columns are not mirrored, the first not at the right");
                    continue;
                }
                if (rtl[7] != 0) findings.Add(key + " :: its first button does not stand at its left, as it stands at its right left to right");
                // Docked across its parent - to the top, the bottom or filling it - a control stands where docking puts it in
                // either direction: the same place. (A dialog the screen made narrower than it was laid out for keeps its docked
                // children at their first width, wider than it, left to right and right to left alike - CI's 1024-px screen.)
                int expected = rtl[9] != 0 ? ltr[0] : ltr[4] - ltr[0] - ltr[2];
                // A dialog's caption buttons follow the title's ink, which right to left is its rightmost letter's: mirrored,
                // they stand off by exactly what that ink differs by (ChromeHost.Place) - nothing more is let through.
                if (ltr.Length > 10 && rtl.Length > 10 && ltr[10] > 0 && rtl[10] > 0) expected += rtl[10] - ltr[10];
                // A line of words measured right to left can come out a few pixels narrower or wider than the same words
                // measured left to right: such a label is held to its leading edge - its right edge where its left was.
                bool words = rtl[8] != 0 && Math.Abs(rtl[2] - ltr[2]) > 1;
                bool aside = words ? Math.Abs(rtl[0] + rtl[2] - (ltr[4] - ltr[0])) > 1
                                    : Math.Abs(rtl[0] - expected) > 1 || Math.Abs(rtl[2] - ltr[2]) > 1;
                if (ltr[4] != rtl[4] || aside || Math.Abs(rtl[1] - ltr[1]) > 1 || Math.Abs(rtl[3] - ltr[3]) > 1)
                    findings.Add(key + " :: stands at " + Box(rtl) + " in " + rtl[4] + ", not mirrored from " + Box(ltr) + " in " + ltr[4] +
                                 " (x " + expected + ")");
            }
            return string.Join("\n", findings.ToArray());
        }

        private static string Box(int[] bounds)
        {
            return bounds[0] + "," + bounds[1] + "," + bounds[2] + "," + bounds[3];
        }

        /// Records where everything under `parent` stands (MirrorAudit), under `where`.
        private static void MirrorRecord(string where, Control parent)
        {
            MirrorRecordOf(where + " ", parent);
        }

        private static void MirrorRecordOf(string path, Control parent)
        {
            for (int index = 0; index < parent.Controls.Count; index++)
            {
                Control child = parent.Controls[index];
                if (!OwnVisible(child)) continue;
                string here = path + "/" + index.ToString(CultureInfo.InvariantCulture) + ":" + child.GetType().Name;
                Rectangle bounds = child.Bounds;
                var host = child as SoftListHost;
                // [x, y, width, height, the parent's width, a list?, its columns mirrored?, a row whose first button is wrong?,
                //  a line of words?, docked across its parent?, where a dialog's caption buttons are held from (GlyphEnd)]
                var record = new[] { bounds.X, bounds.Y, bounds.Width, bounds.Height, parent.ClientSize.Width,
                                     host != null ? 1 : 0, host != null && host.ColumnsMirrored ? 1 : 0,
                                     FirstOutOfPlace(child as FlowLayoutPanel) ? 1 : 0, child is Label ? 1 : 0,
                                     Docked(child, parent) ? 1 : 0, CaptionAnchor(child) };
                if (!mirrored.ContainsKey(here)) mirroredOrder.Add(here);
                mirrored[here] = record;
                // A list's clip holds the list, which Windows does not mirror; a number's parts are Windows' own.
                if (host != null || child is UpDownBase || child is ListClip) continue;
                MirrorRecordOf(here, child);
            }
        }

        /// v0.6.24-beta.2: for a caption button of a dialog's title row, how far in its Close cross is held (ChromeHost.GlyphEnd:
        /// the title's first letter's ink - right to left that of its rightmost letter); 0 for anything else.
        private static int CaptionAnchor(Control child)
        {
            var button = child as CaptionButton;
            var dialog = button == null ? null : button.FindForm() as SoftDialog;
            return dialog == null || dialog.CaptionHost == null ? 0 : Math.Max(0, dialog.CaptionHost.GlyphEnd);
        }

        /// Whether `child` is docked across a window - a dialog's band or body: to its top, its bottom or filling it, with the
        /// window's padding alike on both sides. Such a control stands where docking puts it whichever way the window reads
        /// (MirrorCompare). Docked inside a table, a flowing row or a page that scrolls it is placed by that, mirrored, and is
        /// held to its mirrored place like everything else.
        private static bool Docked(Control child, Control parent)
        {
            if (child.Dock != DockStyle.Top && child.Dock != DockStyle.Bottom && child.Dock != DockStyle.Fill) return false;
            return parent is Form && parent.Padding.Left == parent.Padding.Right;
        }

        /// Whether a row of buttons that flows from the right - the window's button rows, whose first button (the primary
        /// action, or Close beside it) stands at the right - has, mirrored, its first button anywhere but at its left.
        private static bool FirstOutOfPlace(FlowLayoutPanel row)
        {
            if (row == null || !Mirror.Of(row) || row.FlowDirection != FlowDirection.RightToLeft) return false;
            Control first = null;
            int leftmost = int.MaxValue;
            foreach (Control child in row.Controls)
            {
                if (!OwnVisible(child)) continue;
                leftmost = Math.Min(leftmost, child.Left);
                if (first == null) first = child;
            }
            return first != null && first.Left != leftmost;
        }

        /// Every text box that shows shows at least one whole line of its text (issue #34): the part of it its parents
        /// leave in view is as tall as its font's line at least. Walked with the screen-reader check, which reaches
        /// every page and dialog of both editions the audit builds.
        internal static void AuditTextLine(string where, Control control, List<string> findings)
        {
            var box = control as TextBox;
            if (box == null) return;
            int shown = box.Height;
            Rectangle at = new Rectangle(Point.Empty, box.Size);
            for (Control c = box; c.Parent != null; c = c.Parent)
            {
                at.Offset(c.Left, c.Top);
                // A page that scrolls shows what is below its fold when it is scrolled to: it cuts nothing off.
                var page = c.Parent as SoftPage;
                var scroller = c.Parent as ScrollableControl;
                if ((page != null && page.Scrolls) || (scroller != null && scroller.AutoScroll)) break;
                Rectangle room = new Rectangle(Point.Empty, c.Parent.ClientSize);
                at.Intersect(room);
                if (c.Parent is Form) break;
            }
            shown = Math.Min(shown, Math.Max(0, at.Height));
            if (shown < box.Font.Height)
                findings.Add(where + "/" + AuditName(box) + " :: its text is cut off, " + shown + " px shown of a " +
                             box.Font.Height + " px line");
        }

        /// Whether a person can act on `control`: press it, switch it, choose in it, type in it or move through it.
        internal static bool Actionable(Control control)
        {
            return control is ButtonBase || control is ComboBox || control is TextBoxBase || control is UpDownBase ||
                   control is ListView || control is TrackBar;
        }

        /// The name a screen reader says for `control`: its AccessibleName, or else what Windows' accessibility makes of
        /// it; "" when it has none, or cannot be asked.
        internal static string SpokenName(Control control)
        {
            if (!string.IsNullOrEmpty(control.AccessibleName)) return control.AccessibleName;
            try
            {
                return control.AccessibilityObject.Name ?? "";
            }
            catch (Exception)
            {
                return "";
            }
        }

        private static string AuditName(Control control)
        {
            string text = (control.Text ?? "").Replace("\r", " ").Replace("\n", " ");
            if (text.Length == 0 && !string.IsNullOrEmpty(control.AccessibleName)) text = control.AccessibleName;
            if (text.Length > 32) text = text.Substring(0, 32);
            return control.GetType().Name + (text.Length > 0 ? "'" + text + "'" : "");
        }
    }
}
