// Codex Auto Resume - the Settings page: its cards, its rows, its editors, and Save.
//
// Every editor is built from the schema the watcher hands over, so a setting added there
// appears here without an edit. Continuation's own three - the style, the global message and
// the per-reason ones - are the exception, and are written out.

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
        /// The most lines the reopen note takes in the save card before it ends in an ellipsis.
        private const int NoteLines = 6;
        private const TextFormatFlags NoteFormat = TextFormatFlags.WordBreak | TextFormatFlags.TextBoxControl |
                                                   TextFormatFlags.NoPrefix;

        /// The width the reopen note's column is given: the save card's, less the version and `row`, the
        /// buttons, which are as wide as they ask - and the card is as wide as the window, less what the
        /// strip it fills keeps around it.
        ///
        /// From the window's own width, never from the card's, which is the width the card was last laid
        /// out at. The card's height is worked out when the note is shown, and a window that has just been
        /// made narrower has not always laid the card out at its new width by then: measured at the width
        /// the card still had, the note was given the room two lines of it need where four fit in the width
        /// it really gets. That is what the card came out two lines short of on the CI runner - Spanish,
        /// German and French from 150% up, in its fonts - while every window on the machine the layout was
        /// written on laid the card out first and measured the same note right (v0.6.4, measured: the audit
        /// holds the card to both orders now, AuditReopenNote).
        private int NoteWidth(Control row)
        {
            // What a card filling the strip is given: the width docked children are laid out in, less the
            // strip's padding. The strip is docked across the window, so nothing else takes from it.
            return DisplayRectangle.Width - footer.Padding.Horizontal - savebar.Padding.Horizontal
                 - (row.PreferredSize.Width + row.Margin.Horizontal)
                 - reopenNote.Margin.Horizontal - reopenNote.Padding.Horizontal;
        }

        /// How tall the reopen note has to be to show all of it - up to NoteLines lines - in the width its
        /// column has (NoteWidth).
        private int NoteHeight(Control row)
        {
            int width = NoteWidth(row);
            if (width <= 0 || string.IsNullOrEmpty(reopenNote.Text)) return 0;
            // In the lines it is drawn in: Korean between its words (WrapLabel).
            int text = TextRenderer.MeasureText(reopenNote.Lines(width), reopenNote.Font, new Size(width, int.MaxValue), NoteFormat).Height;
            int line = TextRenderer.MeasureText("Ag", reopenNote.Font, new Size(int.MaxValue, int.MaxValue),
                                                TextFormatFlags.SingleLine | TextFormatFlags.NoPrefix).Height;
            return Math.Min(text, NoteLines * line) + reopenNote.Padding.Vertical;
        }

        // The narrowest a button stands, at 96 DPI: a short word's button is this wide.
        private const int ButtonLeast = 112;

        private Button MakeButton(string text, bool primary, EventHandler onClick)
        {
            // Raised on its card, or filled with the accent when it is the page's one primary
            // action. A disabled button of either kind looks like every other that cannot be
            // pressed (see SoftButton), so the accent never marks a dead control.
            var button = new SoftButton(primary);
            button.Text = text;
            button.AutoSize = true;
            button.AutoSizeMode = AutoSizeMode.GrowAndShrink;
            // The panel's button height. Its body is the whole control now, where the old one kept
            // three pixels of a 38-pixel control on every side for its own shadow.
            button.MinimumSize = new Size(Px(ButtonLeast), Px(Brand.ButtonHeight));
            button.Padding = Pad(Brand.ButtonPadLeft, 0, Brand.ButtonPadRight, 0);
            button.Margin = Pad(9, 0, 0, 0);
            button.Click += onClick;
            return button;
        }

        private const int EM_SETMARGINS = 0x00D3;
        private const int EC_LEFTMARGIN = 0x0001;

        // Logical pixels at 96 DPI, picked by looking at 0, 3, 4, 5, 6 and 8 side by side
        // and then measuring the finished window: the edit already inches its text off the
        // border by about a pixel, so four here puts the digit a little over five logical
        // pixels in - between the ComboBox below it, which is tighter, and the point where
        // the number starts to look indented rather than placed.
        private const int INSET = 4;

        [System.Runtime.InteropServices.DllImport("user32.dll", CharSet =
            System.Runtime.InteropServices.CharSet.Auto)]
        private static extern IntPtr SendMessage(IntPtr handle, int message,
                                                 IntPtr wParam, IntPtr lParam);

        private void GiveTextRoom(NumericUpDown spin)
        {
            // A few pixels between the box's left edge and its digit.
            //
            // A NumericUpDown draws its number hard against the border, which reads as a
            // value that has been pushed up against the frame rather than placed in it -
            // and it is the one control here that looks unlike the rest of the window.
            // WinForms exposes no inner padding for it, so the margin goes to the native
            // Edit underneath, through the message the Edit control has always had for
            // exactly this. The alternative - padding the text with spaces - would change
            // the value the control parses and round-trips, which is not a cosmetic change
            // at all.
            //
            // The box does not grow: the margin comes out of the text area inside the
            // border it already has. Alignment, selection, typing and the spinner are
            // untouched, and the inset scales with the display like every other size here.
            foreach (Control child in spin.Controls)
            {
                var edit = child as TextBox;
                if (edit == null) continue;
                // The edit's own handle, not the spinner's: the spinner has one before
                // its child does, and a message sent then goes nowhere quietly. Hooked
                // rather than sent once, because a margin lives on the handle and a
                // handle can be recreated underneath it.
                EventHandler apply = delegate
                {
                    SendMessage(edit.Handle, EM_SETMARGINS, (IntPtr)EC_LEFTMARGIN,
                                (IntPtr)Px(INSET));
                    edit.Invalidate();
                };
                edit.HandleCreated += apply;
                if (edit.IsHandleCreated) apply(edit, EventArgs.Empty);
            }
        }

        private static void IgnoreWheel(Control control)
        {
            // Scrolling the page with the pointer over a spin box or a drop-down would
            // otherwise change the setting under the cursor - silently, and usually all
            // the way to a limit. The wheel belongs to the page, not to the editor, so the
            // turn is handed to the page (a turn marked handled goes no further by itself).
            control.MouseWheel += delegate(object sender, MouseEventArgs e)
            {
                var handled = e as HandledMouseEventArgs;
                if (handled != null) handled.Handled = true;
                Soft.PassWheel(sender as Control, e.Delta);
            };
        }

        // -------------------------------------------------------------------- cards
        private TableLayoutPanel NewGroup(string title, TableLayoutPanel stack)
        {
            TableLayoutPanel card = MakeCard(title);
            stack.Controls.Add(card);
            stack.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            return card;
        }

        private TableLayoutPanel MakeCard(string title)
        {
            // The card IS the layout panel rather than a Panel wrapping one. A Panel
            // measures AutoSize from anchored children only, so a docked AutoSize child
            // reports nothing: the panel keeps its default height and the last row of
            // every group is sliced off, bottom border and all.
            //
            // Its body is the whole control; the ground it stands on draws its lift (see
            // SoftCard). The panel's card padding, and the panel's gap below it.
            var card = new SoftCard();
            HeldAsBuilt(card);
            card.Dock = DockStyle.Fill;
            card.ColumnCount = 1;
            card.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100f));
            card.GrowStyle = TableLayoutPanelGrowStyle.AddRows;
            card.AutoSize = true;
            card.AutoSizeMode = AutoSizeMode.GrowAndShrink;
            card.Margin = Pad(0, 0, 0, Brand.PageGap);
            card.Padding = Pad(Brand.CardPadLeft, Brand.CardPadTop, Brand.CardPadRight, Brand.CardPadBottom);

            var heading = new Label();
            heading.Text = title;
            heading.AutoSize = true;
            heading.ForeColor = Ink;
            // The card heading's size as it has always been; the weight is the panel's.
            heading.Font = Soft.RoleFont("title");
            heading.Margin = Pad(0, 0, 0, 10);
            card.Controls.Add(heading);
            return card;
        }

        private CheckBox NewCheck(string text, bool value, bool box)
        {
            var check = new SoftCheck();
            check.Box = box;
            check.Text = text;
            check.AutoSize = true;
            check.Margin = Pad(0, 3, 0, 3);
            check.Checked = value;
            return check;
        }

        private Label HelpText(string text)
        {
            // Korean broken between its words, as the popup and the panel break it (WrapLabel).
            var label = new WrapLabel();
            label.AutoSize = true;
            label.MaximumSize = new Size(Px(600), 0);
            // Stretched across its card, so it wraps at the card's width: the window is narrower
            // than the line length the maximum allows for.
            label.Anchor = AnchorStyles.Left | AnchorStyles.Right | AnchorStyles.Top;
            label.Text = text;
            label.ForeColor = Secondary;
            label.Margin = Pad(0, 2, 0, 8);
            return label;
        }

        private Label Caption(string text)
        {
            var label = new Label();
            label.AutoSize = true;
            label.Text = text;
            label.ForeColor = Ink;
            label.Font = Soft.RoleFont("heading");
            label.Margin = Pad(0, 10, 0, 4);
            return label;
        }

        /// v0.6.11: what a needs-you notice is told with, and so only matters while When a conversation needs you is on
        /// (needsyou.py): each kind of failure, the stall and the sound.
        internal static bool NeedsYouPart(string name)
        {
            return name != null && (name.StartsWith("notify_needs_you_", StringComparison.Ordinal)
                                    || name == "stall_after" || name == "needs_you_sound");
        }

        // How far in a needs-you part starts: where the words of When a conversation needs you start, 21 + a box of 18
        // + its gap of 10.
        private const int NeedsYouIndent = 49;

        private Control NewRow(string text, Control editor)
        {
            var row = new TableLayoutPanel();
            row.ColumnCount = 2;
            row.RowCount = 1;
            row.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100f));
            row.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
            row.AutoSize = true;
            row.AutoSizeMode = AutoSizeMode.GrowAndShrink;
            row.Dock = DockStyle.Fill;
            row.Margin = Pad(0, 6, 0, 6);
            // Opaque, in the card's own colour. See-through, every repaint of the row and of its
            // label asked the card behind it to paint its background again, shadow and all - 540
            // card backgrounds, 11 seconds, in one measured session of v0.6.3.
            row.BackColor = Card;

            var label = new Label();
            label.Text = text;
            label.AutoSize = true;
            label.Anchor = AnchorStyles.Left | AnchorStyles.Top;
            label.TextAlign = ContentAlignment.MiddleLeft;
            label.AutoEllipsis = true;
            // The label's margins are what reserve the editor's height.
            //
            // TableLayoutPanel measures this row from the label's cell: the editor below is
            // anchored to the top of its cell and does not size the row. So the row is as tall as
            // the label plus its margins and nothing else, and if that is less than the editor
            // really is, the editor's bottom edge is cut away - a child window is clipped to its
            // parent.
            //
            // Both heights change after this method returns, so the margins are worked out again
            // whenever the editor's height or either font changes. Here, before the row has a
            // parent, everything is measured in Control.DefaultFont (Gulim 9pt on a Korean
            // Windows), not the window's font. The window's font arrives when the row joins its
            // card, and a drop-down then takes its real height. v0.6.3 measured once, here: its
            // drop-downs grew past a row sized in the default font, and their bottom edges were
            // cut off by 5 to 10 pixels at every scaling and in every language. The editor's real
            // Height is read as well as its PreferredSize, which for a native drop-down answered
            // 33 for a 42-pixel field.
            //
            // The row ends up the editor's height plus a little, and the leftover is split above
            // and below the label, so its text sits on the editor's centre line.
            Action fit = delegate
            {
                int editorHeight = Math.Max(editor.Height, editor.PreferredSize.Height) + Px(2);
                int labelHeight = label.PreferredSize.Height;
                int lift = Math.Max(0, (editorHeight - labelHeight) / 2);
                var wanted = new Padding(0, lift, Px(12), Math.Max(0, editorHeight - labelHeight - lift));
                // Set only when it changes: the setter lays out the row and its card again.
                if (label.Margin != wanted) label.Margin = wanted;
            };
            fit();
            editor.SizeChanged += delegate { fit(); };
            editor.FontChanged += delegate { fit(); };
            label.FontChanged += delegate { fit(); };

            // Top, not just Right. A Right-only anchor centres the editor vertically in a row
            // that was measured before the editor had its real height, and the editor then hangs
            // below the row's bottom edge. Pinned to the top it starts where the row does, and
            // the margins above keep the row taller than it. A margin on the editor itself does
            // not help: the row is measured from the label's cell, so it would only push the
            // editor further down inside a row that did not grow.
            editor.Anchor = AnchorStyles.Top | AnchorStyles.Right;
            editor.Margin = new Padding(0);
            row.Controls.Add(label, 0, 0);
            row.Controls.Add(editor, 1, 0);
            return row;
        }

        private string Humanise(string name)
        {
            // The catalog is keyed by the setting's own schema name, so adding a setting
            // needs one line in interface.py and nothing here. The English fallback below
            // is what this whole method used to be: a second copy of the vocabulary, in a
            // second language, which is exactly what stopped the window being translated.
            string known = S("field." + name, null);
            if (known != null) return known;
            string text = name;
            if (text.StartsWith("recover_")) text = text.Substring(8);
            else if (text.StartsWith("notify_")) text = text.Substring(7);
            text = text.Replace('_', ' ');
            return char.ToUpper(text[0]) + text.Substring(1);
        }

        // ------------------------------------------------------------------ loading
        // v0.6.23 (perffix): from a read of the settings (Reload) until it is answered or failed: Settings pressed meanwhile
        // waits for the answer before it shows (FinishFirst).
        private bool settingsReloading;

        private void Reload()
        {
            settingsReloading = true;
            // Both reads on a worker, one after the other. The Dashboard's clock takes the
            // bridge lock from a pool thread every five seconds, so reading the schema on
            // this thread stops the window repainting until that read has finished too.
            // Taken before the read, so a change made while it is on its way is looked at again.
            settingsStamp = SettingsStamp();
            CallAsync("describe", null, delegate(Dictionary<string, object> described)
            {
                if (!Ok(described)) { ReloadFailed(described); return; }
                CallAsync("settings", null, delegate(Dictionary<string, object> settings)
                {
                    if (!Ok(settings)) { ReloadFailed(settings); return; }
                    var schema = described["schema"] as List<object>;
                    var current = settings["settings"] as Dictionary<string, object>;
                    if (schema == null || current == null) { ReloadFailed(null); return; }
                    settingsReloading = false;
                    // The first read since the window opened confirms the language and theme it opened
                    // in; a later one - after Restore defaults - may have changed them.
                    bool first = !settingsRead;
                    settingsRead = true;
                    Observe(current, first);
                    // Not in a window that is reopening - and done after all if it stays (FinishReopen), or the
                    // page would go on showing what the settings were, and a Save would write that back.
                    HoldForReopen(delegate
                    {
                        AdoptSettings(current);
                        pendingSchema = schema;
                        pendingSettings = current;
                        // v0.6.23 (perffix): the first read with Settings on screen - a window opened on it, as one reopened
                        // after a language save is - is built a step a turn behind the page as it stands (BuildOnScreen).
                        if (currentPage == "settings" && first && BuildOnScreen()) return;
                        if (currentPage == "settings") BuildPendingEditors();
                        else BuildEditorsLater();
                        // The keyboard where the window this one replaces had it, now that it is there.
                        FocusPending();
                    });
                });
            });
        }

        private void ReloadFailed(Dictionary<string, object> reply)
        {
            settingsReloading = false;
            heroHeld = true;                // until the next read (ApplyStatus), not the next second (Hero)
            headline.Text = S("settings.load_failed", "Could not read the local settings");
            detail.Text = Convert.ToString(Get(reply, "error"), CultureInfo.InvariantCulture);
            header.Invalidate(true);
        }

        /// What the window takes from the settings before any editor exists: whether motion is
        /// reduced, and the Interface language as it is stored.
        private void AdoptSettings(Dictionary<string, object> current)
        {
            Soft.ReduceMotionSetting = Equals(Get(current, "reduce_motion"), true);
            stateDot.Sync();
            loadedInterfaceLanguage = Str(current, "interface_language") ?? "system";
        }

        /// Builds the Settings editors once the first screen is up, when the window did not open on
        /// Settings. They took 0.7-1.2 s of the window's own thread before its first paint, for a
        /// page nobody had asked to see yet; now the header and the first page are painted first,
        /// and the editors are built the next times nothing else is waiting. Switching to Settings
        /// before then builds what is left at once (ShowPage).
        ///
        /// v0.6.23 (the maintainer, 2026-11-11): a step a turn (EditorSteps), never all in one. Built in one turn they held
        /// the window - its light, a hover, a click - for 570-1080 ms after it opened (measured 2026-11-11), the longest
        /// turn it took; in steps of about PrepareSliceMilliseconds the same editors are built in the same order, each
        /// step letting whatever waits go first. Until the last step `buildQueued` stays set, so everything that waits
        /// for the editors (Settled, the pages made ready ahead) waits for all of them.
        ///
        /// v0.6.23 (F2): and no step while a glide is on its way or the window has just had a key or the mouse
        /// (IdleStepWaits, the clock the pages made ready ahead wait on too): the steps ran on every idle turn, between a
        /// hover's frames and ahead of a click, for the first seconds after the window opened.
        private void BuildEditorsLater()
        {
            if (pendingSchema == null || !shown || buildQueued || auditing) return;
            buildQueued = true;
            HearInput(true);
            EventHandler idle = null;
            idle = delegate
            {
                // Nothing left (a switch to Settings built it): done, whatever moves.
                bool left = editorSteps != null || pendingSchema != null;
                if (!IsDisposed && left && (IdleStepWaits() || BuildEditorsStep())) return;
                Application.Idle -= idle;
                HearInput(false);
                buildQueued = false;
            };
            Application.Idle += idle;
        }

        // v0.6.23 (perffix): the editors being built a step a turn with Settings on screen (BuildOnScreen): the idle handler
        // that takes the steps, whether the page host's painting is held for it, and how far it has got - 0 the editors,
        // 1 the page held from laying itself out, 2 its controls' windows made, 3 laid out, 4 shown.
        private EventHandler screenBuildIdle;
        private bool screenBuildHeld;
        private int screenBuildPhase;

        /// v0.6.23 (perffix): the editors built a step a turn while Settings is the page on screen, its first read come.
        /// A window opened on Settings - which a window reopened after a language save is - built them all in the turn the
        /// read came in: 1.5-3.8 s on months of scratch data with a real bridge (the tracer, 2026-11-14), the header's light
        /// and its Loading... standing still all along, and the header filled only after it (from the status read the
        /// build ends with).
        ///
        /// Now what the person sees until it is ready is the page as it stood when the read came - the page host's painting
        /// held, as ShowPage holds it while one page is hidden and the next shown - and then the whole page, at once, as the
        /// old build ended: never a page half built. Behind it the page is taken out of sight and made ready as a page is
        /// made ready ahead: its editors built in the steps BuildEditorsLater takes, held from laying itself out, its
        /// controls' windows made and laid out a slice at a time (MakeSome, LetGoSome), one step an idle turn, whatever
        /// waits going first (the header, a snapshot, a key); then shown as a page made ready is. Its status is read at
        /// the start, so the header fills as soon as it comes. Another page shown meanwhile lets the painting go (ShowPage)
        /// and the rest of the editors are built out of sight; the page is made ready later as any other. False where it is
        /// not done this way: a window not yet on screen, the render mode, an audit or a capture, a page being made ready
        /// already - which build them at once as before.
        private bool BuildOnScreen()
        {
            if (!shown || auditing || rendering || Soft.StillReady != null || IsDisposed || screenBuildIdle != null) return false;
            if (preparing != null || prepareMake != null || prepareHeld != null || !Soft.OwnVisible(columns)) return false;
            if (!Redraw(pageHost, false)) return false;
            screenBuildHeld = true;
            screenBuildPhase = 0;
            columns.Visible = false;
            buildQueued = true;
            screenBuildIdle = delegate { BuildOnScreenStep(); };
            Application.Idle += screenBuildIdle;
            RefreshStatusAsync(null);
            Nudge();
            return true;
        }

        private void BuildOnScreenStep()
        {
            if (screenBuildIdle == null) return;
            if (IsDisposed)
            {
                StopBuildOnScreen();
                return;
            }
            try
            {
                if (currentPage != "settings")
                {
                    // Another page shown meanwhile: ShowPage has let the page host's painting go. What was held of the page is
                    // let go without a layout (it is laid out when it is made ready or shown), and the editors left are
                    // built out of sight.
                    screenBuildHeld = false;
                    ReleaseScreenHolds();
                    if (BuildEditorsStep()) { Nudge(); return; }
                    StopBuildOnScreen();
                    return;
                }
                if (screenBuildPhase == 0)
                {
                    if (!BuildEditorsStep()) screenBuildPhase = 1;
                }
                else if (screenBuildPhase == 1)
                {
                    // As PrepareNext's first step: everything in it that lays others out held, the page first.
                    prepareHeld = HoldWithin(columns);
                    prepareSized = 0;
                    columns.SuspendLayout();
                    prepareHeld.Insert(0, columns);
                    screenBuildPhase = 2;
                }
                else if (screenBuildPhase == 2)
                {
                    if (MakeSome(columns)) screenBuildPhase = 3;
                }
                else if (screenBuildPhase == 3)
                {
                    if (LetGoSome()) screenBuildPhase = 4;
                }
                else
                {
                    columns.PerformLayout();
                    if (!preparedPages.Contains("settings")) preparedPages.Add("settings");
                    ShowBuiltOnScreen();
                    StopBuildOnScreen();
                    FocusPending();
                    return;
                }
            }
            catch (Exception)
            {
                ReleaseScreenHolds();
                if (!IsDisposed && currentPage == "settings") columns.Visible = true;
                StopBuildOnScreen();
                throw;
            }
            Nudge();
        }

        /// The page made ready behind the held painting, shown as ShowPage shows a page: held while it becomes visible, what
        /// lays others out in it let go innermost first, laid out once.
        private void ShowBuiltOnScreen()
        {
            List<Control> inner = HoldWithin(columns);
            columns.SuspendLayout();
            try
            {
                columns.Visible = true;
                LetGoWithin(inner);
                inner = null;
            }
            finally
            {
                if (inner != null)
                    for (int i = inner.Count - 1; i >= 0; i--)
                        if (!inner[i].IsDisposed) inner[i].ResumeLayout(false);
                columns.ResumeLayout(true);
            }
            pageHost.PerformLayout();
        }

        private void ReleaseScreenHolds()
        {
            List<Control> held = prepareHeld;
            prepareHeld = null;
            prepareMake = null;
            if (held != null)
                for (int i = held.Count - 1; i >= 0; i--)
                    if (!held[i].IsDisposed) held[i].ResumeLayout(false);
        }

        private void StopBuildOnScreen()
        {
            if (screenBuildIdle != null) Application.Idle -= screenBuildIdle;
            screenBuildIdle = null;
            buildQueued = false;
            if (screenBuildHeld && !IsDisposed) Redraw(pageHost, true);
            screenBuildHeld = false;
        }

        /// Builds what is left of the editors, all of it, now: the settings read, a Save or a switch to Settings.
        private void BuildPendingEditors()
        {
            while (BuildEditorsStep()) { }
        }

        /// One step of building the editors; true while there are more. Settings read again since the build began
        /// (pendingSchema, which its first step takes) start it again from the beginning, as a build of them would.
        private bool BuildEditorsStep()
        {
            if (pendingSchema != null) editorSteps = EditorSteps(pendingSchema, pendingSettings);
            if (editorSteps == null) return false;
            if (editorSteps.MoveNext()) return true;
            editorSteps = null;
            return false;
        }

        // The build of the editors under way, a step at a time (EditorSteps), or null. A step through the schema's fields
        // takes about PrepareSliceMilliseconds, the slice the pages made ready ahead take too (v0.6.23, R8).
        private IEnumerator<bool> editorSteps;

        private void BuildEditors(List<object> schema, Dictionary<string, object> current)
        {
            editorSteps = EditorSteps(schema, current);
            while (editorSteps.MoveNext()) { }
            editorSteps = null;
        }

        /// The Settings editors built, in steps: each `yield` hands the window's thread back between two of them, after
        /// the General cards and the groups, every PrepareSliceMilliseconds through the schema's fields, before the
        /// Continuation cards and before the page is laid out. The order of everything built is the one a single build
        /// had; only when it is built changes.
        private IEnumerator<bool> EditorSteps(List<object> schema, Dictionary<string, object> current)
        {
            // Whatever was waiting to be built is this, or older than this.
            pendingSchema = null;
            pendingSettings = null;
            if (schema == null || current == null) { ReloadFailed(null); yield break; }
            columns.SuspendLayout();
            foreach (TableLayoutPanel stack in sections.Values)
            {
                // v0.6.23 (G4): what is taken off is disposed once the editors that replace it are built (the last step).
                foreach (Control removed in stack.Controls) retiredEditors.Add(removed);
                stack.Controls.Clear();
                stack.RowStyles.Clear();
            }
            ForgetPins();
            editors.Clear();
            jsonValues.Clear();
            reasonOrder.Clear();
            perReasonValues.Clear();
            perReasonShown = null;

            AdoptSettings(current);

            var fields = new Dictionary<string, Dictionary<string, object>>();
            foreach (object entry in schema)
            {
                var field = entry as Dictionary<string, object>;
                string name = Str(field, "name");
                if (name == null) continue;
                fields[name] = field;
                if (name.StartsWith("custom_message_", StringComparison.Ordinal) && Str(field, "category") != null)
                    reasonOrder.Add(Str(field, "category"));
            }

            // General: the language this window speaks, what Windows does, what it tells you.
            TableLayoutPanel language = NewGroup(S("field.interface_language", "Interface language"), sections["general"]);
            interfaceCombo = LanguageCombo(fields, "interface_language", current);
            interfaceCombo.Anchor = AnchorStyles.Left;
            interfaceCombo.Margin = Pad(0, 0, 0, 6);
            language.Controls.Add(interfaceCombo);
            language.Controls.Add(HelpText(S("help.interface_language",
                "Used by the Dashboard, the notification-area popup, notifications and the panel in Codex.")));
            editors["interface_language"] = interfaceCombo;
            // v0.6.23 (F2): the General cards a few to a step - built in one they were the longest step of all, 190-440
            // ms on months of data with the PC busy (one run each, the idle probe), the light standing still all along.
            yield return true;
            TableLayoutPanel windows = NewGroup(S("group.windows", "Windows"), sections["general"]);
            // First in its card, above the Windows preferences the schema adds.
            // A switch: it turns something that runs on or off (see IsListItem).
            CheckBox startup = NewCheck(S("field.startup", "Run at Windows sign-in"), false, false);
            windows.Controls.Add(startup);
            editors["__startup"] = startup;
            TableLayoutPanel notifications = NewGroup(S("group.notifications", "Notifications"), sections["general"]);
            // v0.6.12: the power action after usage-limit recoveries, the last card - never an editor (SettingsPower.cs).
            BuildPower(sections["general"]);
            yield return true;

            // Automatic recovery: which kinds of interruption may be recovered at all.
            TableLayoutPanel recovery = NewGroup(S("group.recovery", "Automatic recovery"), sections["recovery"]);
            recovery.Controls.Add(HelpText(S("help.recovery",
                "Only kinds of failure the product can recognize are ever recovered. Turning one off stops it; turning one on cannot make an unknown failure recoverable.")));

            // Continuation message: its language and style, the Custom text, and the Preview.
            TableLayoutPanel words = NewGroup(S("group.continuation", "Continuation message"), sections["continuation"]);
            customCard = NewGroup(S("choice.style.custom", "Custom"), sections["continuation"]);
            TableLayoutPanel preview = NewGroup(S("preview.title", "Preview"), sections["continuation"]);

            // Appearance, and the limits nobody needs to change to get started.
            TableLayoutPanel look = NewGroup(S("group.appearance", "Appearance"), sections["appearance"]);
            TableLayoutPanel limits = NewGroup(S("group.limits", "Limits"), sections["advanced"]);
            limits.Controls.Add(HelpText(S("help.limits", "Sets how hard recovery tries before it stops and leaves the task to you.")));
            yield return true;
            // v0.6.15-beta: the Codex homes watched, after the limits - never an editor (SettingsHomes.cs).
            BuildHomes(sections["advanced"]);
            yield return true;

            var slice = Stopwatch.StartNew();
            CheckBox master = null;
            var subordinate = new List<CheckBox>();
            // v0.6.11: When a conversation needs you, and what is told only while it is on (NeedsYouPart).
            CheckBox needsYou = null;
            var needsYouParts = new List<Control>();
            foreach (object entry in schema)
            {
                var field = entry as Dictionary<string, object>;
                string name = Str(field, "name");
                if (name == null) continue;
                string group = Str(field, "group") ?? "advanced";
                TableLayoutPanel host = group == "recovery" ? recovery
                                      : group == "limits" ? limits
                                      : group == "notifications" ? notifications
                                      : group == "windows" ? windows
                                      : group == "appearance" ? look : null;
                // General and Continuation are laid out by hand; the "advanced" fields - which
                // engine binary to run, how far back to look - stay out of the window.
                if (host == null) continue;
                // Relay mode: with it on as the page opens, the Custom waits offer relay mode's lists, bounds and
                // previews (settings RANGES relay_*); a change of it takes effect here from the next Save and reload.
                if (group == "limits" && Equals(Get(current, "relay_mode"), true)) field = RelayView(field);
                // v0.6.11: what the retry preview and the high-limit notice read of the limits' schema.
                if (group == "limits") limitSchema[name] = field;
                // v0.6.16: which kinds of notice stay on screen until clicked (notice_kinds.py) - in the Notifications
                // card whatever its schema group, which keeps it out of the panel and MCP (the maintainer's choice).
                if (name == StayField)
                {
                    BuildStay(notifications, field, current);
                    continue;
                }

                string type = Str(field, "type");
                if (type == "boolean")
                {
                    // A check box for an item of a list, a switch for anything that runs (IsListItem).
                    CheckBox check = NewCheck(Humanise(name), Equals(Get(current, name), true), IsListItem(name));
                    if (Equals(Get(field, "master"), true))
                    {
                        // The heading role, which is built from the family rather than
                        // `new Font(check.Font, Bold)`: that overload can land on a substituted face
                        // and the row then renders in a different typeface from the rest of the window.
                        check.Font = Soft.RoleFont("heading");
                        check.Margin = Pad(0, 2, 0, 6);
                        master = check;
                    }
                    else if (host == notifications && NeedsYouPart(name))
                    {
                        // v0.6.11: subordinate to When a conversation needs you, one step further in - its box or
                        // switch starting where that check box's words do, 21 + 18 + 10.
                        check.Margin = Pad(NeedsYouIndent, 2, 0, 2);
                        needsYouParts.Add(check);
                    }
                    else if (host == notifications)
                    {
                        // Subordinate to the master, its words starting where the master switch's do:
                        // 21 + a box of 18 + its gap of 10 is the switch's 40 + its gap of 9.
                        check.Margin = Pad(21, 2, 0, 2);
                        subordinate.Add(check);
                        if (name == "notify_needs_you") needsYou = check;
                    }
                    host.Controls.Add(check);
                    editors[name] = check;
                    Managed(field, check, host);
                    if (name == "reduce_motion")
                        host.Controls.Add(HelpText(S("help.reduce_motion",
                            "Stops every animation - the status light's breathing, controls that glide, a notification card sliding in - in the Dashboard, the notification-area popup and icon, the notification card, the taskbar button and the panel in Codex, in every design. Windows' own Animation effects setting is always honored as well.")));
                    // When the card gives way to Windows' own notification - Do not disturb, full screen, a screen
                    // reader, a locked or remote session - is said under its switch, never left to be found out.
                    if (name == "notification_card")
                        host.Controls.Add(HelpText(S("help.notification_card",
                            "Notifications appear as a card beside the notification area and are also kept in Windows' notification center. When this is off - or while Do not disturb is on, an app is full screen, a screen reader is running, or the session is locked or remote - Windows shows its own notification instead.")));
                    // v0.6.9: when the watcher starts, said under its switch - beside sign-in, not instead of it.
                    if (name == "start_with_codex")
                        host.Controls.Add(HelpText(S("help.start_with_codex",
                            "Codex starts this plugin whenever it opens, and the watcher starts with it if it is not already running. This is separate from starting at sign-in: either or both can be on. It changes nothing about what is recovered.")));
                    // v0.6.11: what a needs-you notice is and what its sound changes, under the last of its settings.
                    if (name == "needs_you_sound")
                        host.Controls.Add(HelpText(S("help.needs_you_sound",
                            "For a failure this product never resumes, and for a turn that has recorded nothing new for the time chosen above: one notification each, with what to do next in Codex and a button to these settings. Nothing is resumed or sent for them. A turn that has not moved may simply still be working. With a sound on, Windows shows these notifications itself, even when notifications are cards, and its Do not disturb holds them back.")));
                    // v0.6.11: what waiting for an internet connection does, under its switch.
                    if (name == "wait_for_network")
                        host.Controls.Add(HelpText(S("help.wait_for_network",
                            "When a recovery is due, Windows is asked whether this PC is connected to the internet before Codex's usage is read. While Windows reports no connection it waits, and looks again every minute. Nothing is sent to find out. Behind some proxies Windows reports no internet when there is; leave this off there.")));
                    // v0.6.11: what the status file holds, under its switch.
                    if (name == "status_file")
                        host.Controls.Add(HelpText(S("help.status_file",
                            "After every check the watcher writes status.json in its settings folder, for a tool of your own to read: whether it runs, whether recovery is on, how many tasks wait and when the next is looked at, and Codex's usage as last read. It holds no conversation, name or path. Nothing in this product reads it, and it is removed when this is off.")));
                    // Relay mode: what it lifts, and that turning it off brings it all back, under its switch.
                    if (name == "relay_mode")
                        host.Controls.Add(HelpText(S("help.relay_mode",
                            "For Codex signed in with an API key through a relay service, where no ChatGPT usage can be read. While it is on: a task is continued even though Codex has no account to read usage from; one conversation may be continued every 15 seconds and up to 96 times a day, and the second to fifth Custom waits can be as short as 15 seconds; and a paused goal - one you paused yourself included - in a conversation the running Codex app does not have open is set active again, and while it carries that conversation on, the usual continuation waits, for up to 10 minutes. Turn it off and every usual protection is back.")));
                    // v0.6.11: what observe only does, under its switch.
                    if (name == "observe_only")
                        host.Controls.Add(HelpText(S("help.observe_only",
                            "Every check still runs, and when a continuation would have been sent is shown in Pending, History and the timeline; nothing is sent. Turn it off to let recovery send again.")));
                    // v0.6.11: the waits the retry timing comes to, under jitter, which lengthens them.
                    if (name == "retry_jitter")
                    {
                        retryJitter = check;
                        retryPreview = HelpText("");
                        host.Controls.Add(retryPreview);
                        check.CheckedChanged += delegate { UpdateRetryPreview(); };
                    }
                }
                else if (type == "integer")
                {
                    // A number in a well, as the panel's number field is. Everything is still read
                    // from and written to the NumericUpDown inside it.
                    var number = new SoftNumber();
                    NumericUpDown spin = number.Spin;
                    GiveTextRoom(spin);
                    spin.Minimum = field.ContainsKey("min") ? (decimal)(double)field["min"] : 0;
                    spin.Maximum = field.ContainsKey("max") ? (decimal)(double)field["max"] : 100;
                    decimal value = current.ContainsKey(name) ? (decimal)(double)current[name] : spin.Minimum;
                    spin.Value = Math.Min(spin.Maximum, Math.Max(spin.Minimum, value));
                    IgnoreWheel(spin);
                    host.Controls.Add(NewRow(Humanise(name), number));
                    editors[name] = spin;
                    // v0.6.19: a key that is a ceiling (the attempts) holds the field's maximum to it and
                    // leaves it editable below; any other key greys it.
                    if (!ManagedCeiling(field, spin, host)) Managed(field, number, host);
                    // v0.6.11: a limit above its "high" is warned of, under the three limits, while it is.
                    if (field.ContainsKey("high")) spin.ValueChanged += delegate { UpdateHighLimits(); };
                    if (name == "max_chain_continuations")
                    {
                        highLimits = new SoftCallout(S("warn.high_limits",
                            "These limits are high: a task that keeps failing can be continued many times before it stops, and every continuation uses your Codex usage."));
                        highLimits.Anchor = AnchorStyles.Left | AnchorStyles.Right | AnchorStyles.Top;
                        highLimits.Margin = Pad(0, 2, 0, 8);
                        host.Controls.Add(highLimits);
                    }
                }
                else if (type == "string" && field.ContainsKey("choices"))
                {
                    // Displayed translated, stored untranslated. `Choice` keeps the two
                    // apart, so Save writes "normal" whatever the label says - a settings
                    // file that changes meaning with the display language would be a bug
                    // the user could not see until the watcher read it back.
                    // Each theme's labels are its own: the Theme's "Use system setting", the panel
                    // theme's "Same as Theme" and "Codex's theme", and both themes' Light and Dark -
                    // and the Design's (v0.6.10), whose Soft and Plain are no other setting's words.
                    bool themed = name == "theme" || name == "panel_theme" || name == "design";
                    SoftCombo combo = ChoiceCombo(field, current, themed ? "choice." + name + "." : "choice.");
                    Control choiceRow = NewRow(Humanise(name), combo);
                    host.Controls.Add(choiceRow);
                    editors[name] = combo;
                    Managed(field, combo, host);
                    // v0.6.11: how long a turn may not move, under When a conversation needs you as its kinds are.
                    if (host == notifications && NeedsYouPart(name))
                    {
                        choiceRow.Margin = Pad(NeedsYouIndent, 6, 0, 6);
                        needsYouParts.Add(choiceRow);
                    }
                    if (name == "theme")
                        host.Controls.Add(HelpText(S("help.theme",
                            "Light or dark for the Dashboard, the notification-area popup and the notification card, and for the panel in Codex while Theme in Codex is Same as Theme. Use system setting follows Windows for the first three and Codex's own theme for the panel.")));
                    if (name == "panel_theme")
                        host.Controls.Add(HelpText(S("help.panel_theme",
                            "Light or dark for the panel in Codex alone. Same as Theme uses the choice above; Codex's theme follows Codex whatever the Theme is.")));
                    if (name == "design")
                        host.Controls.Add(HelpText(S("help.design",
                            "Soft is the raised, neumorphic design; Classic (v0.6.2) is flat, with accent bars; Plain is flat and grey.")));
                    // v0.6.11: what quiet hours do, under the last of their three; and what a tier does, under the
                    // default one.
                    if (name == "quiet_hours_days")
                        host.Controls.Add(HelpText(S("help.quiet_hours_days",
                            "A recovery that falls due during quiet hours waits until they end; nothing else about it changes. Hours that run past midnight belong to the day they start on. Time spent in them does not count toward giving up on a usage limit.")));
                    if (name == "default_tier")
                        host.Controls.Add(HelpText(S("help.default_tier",
                            "For every conversation without a choice of its own, and for interruptions detected from then on; choose for one conversation from its task's row in Pending. After a chance to object shows a notification first and sends only once the time to object has passed. Ask me first and Only notify me send nothing until you let the task continue.")));
                    // v0.6.11: what a new conversation gets, and which projects may resume, under each.
                    if (name == "new_conversation_policy")
                        host.Controls.Add(HelpText(S("help.new_conversation_policy",
                            "Only notify me gives a conversation this product has never seen that choice as its own, so nothing is sent for it until you let a task continue or change how it resumes from its task's row.")));
                    if (name == "project_policy")
                        host.Controls.Add(HelpText(S("help.project_policy",
                            "Let this project resume and Hold this project for me are on a task's row in Pending and in the popup. A task of any other project, or of one that cannot be read, waits for you and is never dropped. For interruptions detected from then on; holding a project from a row also holds what it has waiting.")));
                    // v0.6.11: the Custom waits, the time ceiling and the two guards, each said under itself.
                    if (name == "retry_timing" || name.StartsWith("retry_wait_", StringComparison.Ordinal))
                        combo.SelectedIndexChanged += delegate { UpdateRetryPreview(); };
                    if (name == "retry_wait_5")
                        host.Controls.Add(HelpText(S("help.retry_wait_5",
                            "Used only when Retry timing is Custom. The first wait comes before a task's first continuation, each later one after a continuation of the same task failed again, and the fifth before every attempt after that. A rate limit's first wait is at least a minute, and a wait Codex names is never cut short. Whatever you choose, one conversation gets a continuation at most every 15 minutes and 5 times a day.")));
                    if (name == "chain_time_ceiling")
                        host.Controls.Add(HelpText(S("help.chain_time_ceiling",
                            "Measured from a task's first temporary failure to its latest, so time spent waiting - postponed, in quiet hours, or for the app - never counts. Usage limits are not affected. Give attempts back gives the time back too.")));
                    if (name == "task_changed_guard")
                        host.Controls.Add(HelpText(S("help.task_changed_guard",
                            "Just before a continuation is sent, the conversation's model and approval mode and the git branch or commit of its folder are compared with when it stopped. Hold it for me waits until you let it continue; Resume, and tell me sends it and says so on the notification. Only a digest is kept, and nothing is read while this is Off. For interruptions detected from then on.")));
                    // v0.6.11: what a long sleep holds, and what keeping this PC awake does, each under itself.
                    if (name == "ask_after_sleep_minutes")
                        host.Controls.Add(HelpText(S("help.ask_after_sleep_minutes",
                            "After this PC slept for longer than this, a recovery that fell due while it slept waits for you: one notification says how long it slept, and Pending lets each task continue or not. Nothing is sent until you do. While this or Keep this PC awake is on, the watcher also looks again as soon as the PC wakes.")));
                    if (name == "keep_awake_hours")
                        host.Controls.Add(HelpText(S("help.keep_awake_hours",
                            "While a task waits, Windows is asked not to let this PC sleep on its own, for at most the hours chosen each time tasks start waiting; the display may still turn off. Closing the lid or choosing Sleep still sleeps the PC, and no Windows setting is changed. On mains power only lets it sleep on battery as usual.")));
                    // v0.6.11: what the memory guard does, under its limit.
                    if (name == "memory_guard_limit")
                        host.Controls.Add(HelpText(S("help.memory_guard_limit",
                            "After every check, the memory the watcher has committed is compared with this. Warn me says so once and goes on; Warn me, then stop the watcher also stops it before its next check - nothing waiting is lost - and it stays stopped until you start it again. Diagnostics shows the most it has used. Nothing is compared while this is Off.")));
                    if (name == "context_guard")
                        host.Controls.Add(HelpText(S("help.context_guard",
                            "Codex's own count, read when an interruption is detected, where Codex keeps one. Show them in Pending puts the count beside the task; a Hold choice also keeps a task whose conversation has used more waiting until you let it continue. Nothing is read while this is Off. For interruptions detected from then on.")));
                }
                if (slice.ElapsedMilliseconds >= PrepareSliceMilliseconds)
                {
                    yield return true;
                    slice.Restart();
                }
            }
            // v0.6.23 (F2): the two lines the limits say, and what follows the notifications' switch, a step each (one
            // step of 110-180 ms together).
            UpdateRetryPreview();
            yield return true;
            UpdateHighLimits();
            yield return true;
            if (master != null)
            {
                // Progressive disclosure for notifications: the individual events only matter
                // while notifications are on, so they are live only then.
                CheckBox governing = master, told = needsYou;
                EventHandler follow = delegate
                {
                    foreach (CheckBox sub in subordinate) sub.Enabled = governing.Checked;
                    // v0.6.11: a needs-you notice's kinds, its stall and its sound only matter while it is told at all -
                    // When a conversation needs you on, under notifications on (needsyou.told) - so they are live only then.
                    bool live = governing.Checked && (told == null || told.Checked);
                    foreach (Control part in needsYouParts) part.Enabled = live;
                };
                governing.CheckedChanged += follow;
                if (told != null) told.CheckedChanged += follow;
                follow(governing, EventArgs.Empty);
            }
            yield return true;

            // v0.6.23 (round 5): the Continuation cards a card a step, and the page laid out a step before its section is
            // shown - each of the two was one step of 130-310 ms on an installation that had run for months.
            IEnumerator<bool> continuation = ContinuationSteps(fields, current, words, preview);
            while (continuation.MoveNext()) yield return true;
            yield return true;

            columns.ResumeLayout(true);
            yield return true;
            ShowSection(currentSection);
            yield return true;
            // What unsaved edits are measured from: the page as it was built (nothing can change it in between: a switch to
            // Settings builds what is left at once).
            baseline = EditorValues();
            CheckBox startupCheck = editors.ContainsKey("__startup") ? editors["__startup"] as CheckBox : null;
            startupBaseline = startupCheck != null && startupCheck.Checked;
            // Not read yet: until a status read says what Windows holds (ApplyStatus), Save leaves the entry alone.
            startupKnown = false;
            // v0.6.23: Save in the accent only once something differs from this (ShowSaveLook).
            WatchEdits(columns);
            ShowSaveLook();
            if (!auditing) RefreshStatusAsync(null);
            // v0.6.23 (G4): the editors this build replaced - Restore defaults, or the settings read again - disposed now
            // that each has its successor. Clear only took them off: each kept its window handle, and everything it
            // holds, for the life of the process.
            List<Control> retired = retiredEditors;
            retiredEditors = new List<Control>();
            foreach (Control old in retired) old.Dispose();
        }

        // v0.6.23 (G4): what the builds of the editors under way took off the page, disposed at the end of the build.
        private List<Control> retiredEditors = new List<Control>();

        private IEnumerator<bool> ContinuationSteps(Dictionary<string, Dictionary<string, object>> fields,
                                                    Dictionary<string, object> current, TableLayoutPanel words,
                                                    TableLayoutPanel preview)
        {
            continuationCombo = LanguageCombo(fields, "continuation_language", current);
            words.Controls.Add(NewRow(S("field.continuation_language", "Continuation language"), continuationCombo));
            words.Controls.Add(HelpText(S("help.continuation_language",
                "The language of the message sent to Codex. Unless it follows the interface, changing the interface language leaves it as it is.")));
            editors["continuation_language"] = continuationCombo;

            words.Controls.Add(Caption(S("field.continuation_style", "Message style")));
            styleGroup = new ChoiceGroup();
            styleGroup.Dock = DockStyle.Fill;
            styleGroup.Font = Font;
            styleGroup.Margin = Pad(0, 2, 0, 4);
            styleGroup.AccessibleName = S("field.continuation_style", "Message style");
            Dictionary<string, object> styleField;
            List<object> styles = fields.TryGetValue("continuation_style", out styleField) ? Items(styleField, "choices") : null;
            if (styles == null) styles = new List<object> { "minimal", "standard", "detailed", "custom" };
            foreach (object choice in styles)
            {
                string style = Convert.ToString(choice, CultureInfo.InvariantCulture);
                styleGroup.Add(new ChoiceCard(style, S("choice.style." + style, style), S("help.style." + style, "")));
            }
            styleGroup.Value = Str(current, "continuation_style") ?? "standard";
            if (styleGroup.Value == null) styleGroup.Value = "standard";
            words.Controls.Add(styleGroup);
            ChoiceGroup chosenStyle = styleGroup;
            jsonValues["continuation_style"] = delegate { return Json.Escape(chosenStyle.Value ?? "standard"); };

            yield return true;
            // Custom: shown only while Custom is the style. Its text is sent exactly as it is
            // typed; the only change made is the one the text box makes itself - Windows line
            // breaks are stored as plain ones.
            Dictionary<string, object> modeField;
            modeCombo = ChoiceCombo(fields.TryGetValue("custom_message_mode", out modeField) ? modeField : null,
                                    current, "choice.custom_mode.");
            modeCombo.Width = Px(300);
            customCard.Controls.Add(NewRow(S("field.custom_message_mode", "Use the message for"), modeCombo));
            editors["custom_message_mode"] = modeCombo;

            customCard.Controls.Add(Caption(S("custom.global_title", "Message for every interruption")));
            globalText = TextArea(FromStored(Str(current, "custom_message")),
                                  S("custom.global_title", "Message for every interruption"));
            customCard.Controls.Add(globalText);
            globalCount = CountLabel();
            customCard.Controls.Add(TextFooter(globalText, globalCount));
            SoftTextArea global = globalText;
            jsonValues["custom_message"] = delegate { return TextJson(global.Box.Text); };
            // v0.6.23 (F2): the Custom card in three steps (one of 100-190 ms).
            yield return true;

            // A ground in the card's colour: the Clear button in it is lifted on it (see Ground).
            perReasonPanel = new SoftStack();
            perReasonPanel.ColumnCount = 1;
            perReasonPanel.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100f));
            perReasonPanel.GrowStyle = TableLayoutPanelGrowStyle.AddRows;
            perReasonPanel.AutoSize = true;
            perReasonPanel.AutoSizeMode = AutoSizeMode.GrowAndShrink;
            perReasonPanel.Dock = DockStyle.Fill;
            perReasonPanel.Margin = new Padding(0);
            perReasonPanel.BackColor = Card;
            perReasonPanel.Controls.Add(Caption(S("custom.per_reason_title", "Message for one kind of interruption")));
            perReasonCombo = new SoftCombo();
            perReasonCombo.Width = Px(260);
            IgnoreWheel(perReasonCombo);
            foreach (string category in reasonOrder)
            {
                perReasonCombo.Items.Add(new Choice(category, S("reason." + category, category)));
                perReasonValues[category] = FromStored(Str(current, "custom_message_" + category));
                string key = category;
                jsonValues["custom_message_" + key] = delegate { return TextJson(PerReasonValue(key)); };
            }
            perReasonPanel.Controls.Add(NewRow(S("custom.edit_for", "Message for"), perReasonCombo));
            perReasonText = TextArea("", S("custom.per_reason_title", "Message for one kind of interruption"));
            perReasonPanel.Controls.Add(perReasonText);
            perReasonCount = CountLabel();
            perReasonPanel.Controls.Add(TextFooter(perReasonText, perReasonCount));
            customCard.Controls.Add(perReasonPanel);
            perReasonCombo.SelectedIndexChanged += delegate { SwitchPerReason(); SchedulePreview(); };
            if (perReasonCombo.Items.Count > 0) perReasonCombo.SelectedIndex = 0;
            yield return true;

            customRefusal = HelpText("");
            customRefusal.ForeColor = Palette.Danger;
            customCard.Controls.Add(customRefusal);
            customCard.Controls.Add(HelpText(S("custom.placeholders", "You can use {reason}, {category}, {attempt}, {max_attempts} and {reset_time}.")));
            customCard.Controls.Add(HelpText(S("custom.verbatim",
                "Sent exactly as written. It is never translated or reworded, and changing either language leaves it as it is.")));
            customCard.Controls.Add(HelpText(S("custom.fallback",
                "An empty message falls back to the message for every interruption, and then to the Standard message.")));

            yield return true;
            // Preview: the exact text, from the same function the watcher sends with.
            previewReason = new SoftCombo();
            previewReason.Width = Px(260);
            IgnoreWheel(previewReason);
            foreach (string category in reasonOrder)
                previewReason.Items.Add(new Choice(category, S("reason." + category, category)));
            if (previewReason.Items.Count > 0) previewReason.SelectedIndex = 0;
            preview.Controls.Add(NewRow(S("preview.for", "Preview for"), previewReason));
            previewText = new SoftQuote();
            previewText.Dock = DockStyle.Fill;
            previewText.Font = Font;
            previewText.Margin = Pad(0, 6, 0, 4);
            previewText.AccessibleName = S("preview.title", "Preview");
            preview.Controls.Add(previewText);
            previewSource = HelpText("");
            preview.Controls.Add(previewSource);
            preview.Controls.Add(HelpText(S("preview.note",
                "This is the text that will be sent. The watcher adds one line after it to recognize the exact turn it starts.")));
            // v0.6.23 (F2): the Preview card, and what each choice above it follows, a step each (one of 90-100 ms).
            yield return true;

            interfaceCombo.SelectedIndexChanged += delegate { RelabelFollow(); SchedulePreview(); };
            continuationCombo.SelectedIndexChanged += delegate { SchedulePreview(); };
            styleGroup.ValueChanged += delegate { UpdateContinuationVisibility(); SchedulePreview(); };
            modeCombo.SelectedIndexChanged += delegate { UpdateContinuationVisibility(); SchedulePreview(); };
            previewReason.SelectedIndexChanged += delegate { SchedulePreview(); };
            RelabelFollow();
            UpdateContinuationVisibility();
            SchedulePreview();
        }

        private SoftCombo LanguageCombo(Dictionary<string, Dictionary<string, object>> fields, string name,
                                        Dictionary<string, object> current)
        {
            var combo = new SoftCombo();
            combo.Width = Px(300);
            IgnoreWheel(combo);
            Dictionary<string, object> field;
            List<object> choices = fields.TryGetValue(name, out field) ? Items(field, "choices") : null;
            if (choices == null) choices = new List<object>();
            string value = Str(current, name);
            int index = 0;
            foreach (object choice in choices)
            {
                string locale = Convert.ToString(choice, CultureInfo.InvariantCulture);
                if (locale == value) index = combo.Items.Count;
                combo.Items.Add(new Choice(locale, LanguageLabel(locale)));
            }
            if (combo.Items.Count > 0) combo.SelectedIndex = index;
            combo.AccessibleName = S("field." + name, name);
            return combo;
        }

        private string LanguageLabel(string locale)
        {
            if (locale == "system")
                return S("choice.language.system", "System ({language})", "language", Endonym(systemLanguage));
            if (locale == "follow")
                return S("choice.continuation_language.follow", "Same as the interface ({language})", "language",
                         Endonym(InterfaceLocale()));
            return Endonym(locale);
        }

        private string Endonym(string locale)
        {
            object name;
            return locale != null && endonyms.TryGetValue(locale, out name) && name is string ? (string)name : locale;
        }

        /// The interface language as currently chosen on this page, resolved.
        private string InterfaceLocale()
        {
            var chosen = interfaceCombo == null ? null : interfaceCombo.SelectedItem as Choice;
            string value = chosen == null ? loadedInterfaceLanguage : chosen.Value;
            return string.IsNullOrEmpty(value) || value == "system" ? systemLanguage : value;
        }

        /// "Same as the interface (...)" names the interface language, so it follows that choice.
        private void RelabelFollow()
        {
            if (continuationCombo == null || continuationCombo.Items.Count == 0) return;
            var first = continuationCombo.Items[0] as Choice;
            if (first == null || first.Value != "follow") return;
            int keep = continuationCombo.SelectedIndex;
            continuationCombo.Items[0] = new Choice("follow", LanguageLabel("follow"));
            continuationCombo.SelectedIndex = keep;
        }

        // ------------------------------------------------------ the waits, and high limits (v0.6.11)
        // The limits' schema as the page was built from it, the line under jitter that says what the retry timing
        // comes to, and the notice under the three limits while one is above its "high".
        private readonly Dictionary<string, Dictionary<string, object>> limitSchema =
            new Dictionary<string, Dictionary<string, object>>();
        private Label retryPreview;
        private CheckBox retryJitter;
        private SoftCallout highLimits;

        /// The waits before attempts 1 to 5 as the watcher keeps them (ladder.preview): a preset's from the table the
        /// schema carries on Retry timing, Custom's the five chosen - whose lists already start at the floor - and the
        /// jitter that may lengthen each, as the page stands now, before Save.
        private void UpdateRetryPreview()
        {
            if (retryPreview == null) return;
            var steps = new List<string>();
            for (int step = 1; step <= 5; step++) steps.Add(ChoiceOf("retry_wait_" + step.ToString(CultureInfo.InvariantCulture)));
            var waits = new List<string>();
            foreach (double seconds in PreviewWaits(limitSchema, ChoiceOf("retry_timing"), steps)) waits.Add(Duration(seconds));
            string line = waits.Count == 0 ? "" : S("retry.preview",
                "Waits before attempts 1 to 5, if each continuation fails at once: {waits}", "waits",
                string.Join(" · ", waits.ToArray()));
            if (line.Length > 0 && retryJitter != null && retryJitter.Checked)
                line += " " + S("retry.preview_jitter", "Each may be up to a fifth longer.");
            if (retryPreview.Text != line) retryPreview.Text = line;
        }

        /// The waits, in seconds, that `timing` comes to, looked up in the limits' schema - a preset's in the table
        /// Retry timing carries, Custom's the seconds of the five `steps` chosen - or none when the schema has none of
        /// it. A lookup, never a sum: the one place the waits are worked out is ladder.preview, and
        /// tests/test_gui_v0611_waits.py holds this to it.
        internal static List<double> PreviewWaits(Dictionary<string, Dictionary<string, object>> limitSchema,
                                                  string timing, IList<string> steps)
        {
            var found = new List<double>();
            Dictionary<string, object> field;
            if (limitSchema == null || timing == null) return found;
            if (timing == "custom")
            {
                for (int step = 1; step <= 5; step++)
                {
                    string chosen = steps != null && steps.Count >= step ? steps[step - 1] : null;
                    string name = "retry_wait_" + step.ToString(CultureInfo.InvariantCulture);
                    var seconds = limitSchema.TryGetValue(name, out field) ? Map(field, "seconds") : null;
                    object value;
                    // v0.6.11: a wait of the person's own is read from its words (SettingsOwn.cs); every one of them lies
                    // within its bounds, which start at the floor after the first, so the floor adds nothing to it.
                    double own = seconds == null || chosen == null || seconds.ContainsKey(chosen) ? -1 : OwnAmount(Map(field, "custom"), chosen);
                    if (own >= 0)
                    {
                        found.Add(own);
                        continue;
                    }
                    if (seconds == null || chosen == null || !seconds.TryGetValue(chosen, out value) || !(value is double))
                        return new List<double>();
                    found.Add((double)value);
                }
                return found;
            }
            var waits = limitSchema.TryGetValue("retry_timing", out field) ? Map(field, "waits") : null;
            object list;
            if (waits != null && waits.TryGetValue(timing, out list) && list is List<object>)
                foreach (object value in (List<object>)list)
                    if (value is double) found.Add((double)value);
            return found;
        }

        /// Relay mode: each list a Custom wait or the retry timing draws, and the schema's name for it while relay mode is on.
        static readonly string[][] RelayKeys =
        {
            new[] { "choices", "relay_choices" }, new[] { "seconds", "relay_seconds" },
            new[] { "custom", "relay_custom" }, new[] { "waits", "relay_waits" },
        };

        /// Relay mode: a limits field's schema as relay mode draws it - each of "choices", "seconds", "custom" and
        /// "waits" replaced by its "relay_" counterpart where the schema carries one; the field itself where it has none.
        internal static Dictionary<string, object> RelayView(Dictionary<string, object> field)
        {
            if (field == null) return null;
            Dictionary<string, object> view = null;
            foreach (string[] pair in RelayKeys)
            {
                object relay;
                if (!field.TryGetValue(pair[1], out relay) || relay == null) continue;
                if (view == null) view = new Dictionary<string, object>(field);
                view[pair[0]] = relay;
            }
            return view ?? field;
        }

        /// Whether any limit in `values` is above the "high" the limits' schema gives it.
        internal static bool AnyHigh(Dictionary<string, Dictionary<string, object>> limitSchema,
                                     Dictionary<string, double> values)
        {
            if (limitSchema == null || values == null) return false;
            foreach (string name in limitSchema.Keys)
            {
                var field = limitSchema[name];
                object limit = Get(field, "high");
                double value;
                if (limit is double && values.TryGetValue(name, out value) && value > (double)limit) return true;
            }
            return false;
        }

        /// The value a drop-down of the page holds now, or null.
        private string ChoiceOf(string name)
        {
            Control editor;
            var combo = editors.TryGetValue(name, out editor) ? editor as SoftCombo : null;
            var chosen = combo == null ? null : combo.SelectedItem as Choice;
            return chosen == null ? null : chosen.Value;
        }

        /// The notice under the three limits, shown while any is above the "high" its schema gives it.
        private void UpdateHighLimits()
        {
            if (highLimits == null) return;
            var values = new Dictionary<string, double>();
            foreach (var pair in editors)
            {
                var spin = pair.Value as NumericUpDown;
                if (spin != null) values[pair.Key] = (double)spin.Value;
            }
            bool high = AnyHigh(limitSchema, values);
            if (Soft.OwnVisible(highLimits) != high) highLimits.Visible = high;
        }

        /// v0.6.11: a setting an administrator's policy key decides ("managed" in its schema) is drawn as it
        /// stands, greyed, with one line under it saying who set it. Save still sends what it shows, which the
        /// bridge keeps out of the file (managed.admit), so the person's own choice is there when the key goes.
        private void Managed(Dictionary<string, object> field, Control editor, TableLayoutPanel host)
        {
            if (!Equals(Get(field, "managed"), true)) return;
            editor.Enabled = false;
            host.Controls.Add(HelpText(S("settings.managed", "Set by your administrator.")));
        }

        /// v0.6.19: a number an administrator's key holds under a ceiling (its schema's `ceiling`, managed.ceilings)
        /// stays editable, with its maximum held to the ceiling and the ceiling said under it - managed.admit keeps
        /// any value up to there. False, and nothing done, for every other field.
        private bool ManagedCeiling(Dictionary<string, object> field, NumericUpDown spin, TableLayoutPanel host)
        {
            if (!Equals(Get(field, "managed"), true) || !(Get(field, "ceiling") is double)) return false;
            decimal ceiling = Math.Max(spin.Minimum, Math.Min(spin.Maximum, (decimal)(double)Get(field, "ceiling")));
            if (spin.Value > ceiling) spin.Value = ceiling;
            spin.Maximum = ceiling;
            host.Controls.Add(HelpText(S("settings.managed_ceiling", "Your administrator allows at most {n}.",
                "n", (int)ceiling)));
            return true;
        }

        // ------------------------------------------------------------------ v0.6.16: notices that stay until clicked
        /// The setting that keeps notices of the kinds chosen on screen until clicked (notice_kinds.FIELD).
        internal const string StayField = "notices_stay";

        // Each kind's box, by id, in the order the schema lists them.
        private readonly List<KeyValuePair<string, CheckBox>> stayBoxes = new List<KeyValuePair<string, CheckBox>>();

        /// A heading, one box per kind the schema lists (its `kinds`) - each named by the catalog key the schema
        /// gives it (`keys`), or by the words an edition registered it with (`labels`) - and what it does, under
        /// them. Saved as the ids of the boxes ticked, in the schema's order.
        private void BuildStay(TableLayoutPanel host, Dictionary<string, object> field, Dictionary<string, object> current)
        {
            stayBoxes.Clear();
            var heading = new WrapLabel();
            heading.AutoSize = true;
            heading.Font = Soft.RoleFont("label");
            heading.Text = S("field.notices_stay", "Keep on screen until clicked");
            heading.Margin = Pad(0, 10, 0, 2);
            host.Controls.Add(heading);
            var chosen = new HashSet<string>();
            foreach (object id in Items(current, "notices_stay") ?? new List<object>())
                chosen.Add(Convert.ToString(id, CultureInfo.InvariantCulture));
            var keys = Map(field, "keys");
            var labels = Map(field, "labels");
            foreach (object choice in Items(field, "kinds") ?? new List<object>())
            {
                string id = Convert.ToString(choice, CultureInfo.InvariantCulture);
                string label = Str(labels, id) ?? S(Str(keys, id) ?? id, id);
                CheckBox box = NewCheck(label, chosen.Contains(id), true);
                box.Margin = Pad(21, 2, 0, 2);
                host.Controls.Add(box);
                stayBoxes.Add(new KeyValuePair<string, CheckBox>(id, box));
            }
            Managed(field, heading, host);
            if (Equals(Get(field, "managed"), true))
                foreach (KeyValuePair<string, CheckBox> pair in stayBoxes) pair.Value.Enabled = false;
            host.Controls.Add(HelpText(S("help.notices_stay",
                "A notification of a kind chosen here stays on screen until you click it, instead of going away by itself after a while: the card beside the notification area, or Windows' own notification, which then has a button to close it.")));
            jsonValues["notices_stay"] = StayJson;
        }

        /// The ids of the kinds ticked, as a JSON array in the order they are listed.
        private string StayJson()
        {
            var json = new StringBuilder("[");
            foreach (KeyValuePair<string, CheckBox> pair in stayBoxes)
            {
                if (!pair.Value.Checked) continue;
                if (json.Length > 1) json.Append(',');
                json.Append(Json.Escape(pair.Key));
            }
            return json.Append(']').ToString();
        }

        private SoftCombo ChoiceCombo(Dictionary<string, object> field, Dictionary<string, object> current, string prefix)
        {
            var combo = new SoftCombo();
            IgnoreWheel(combo);
            string name = Str(field, "name");
            List<object> choices = Items(field, "choices") ?? new List<object>();
            string value = name == null ? null : Str(current, name);
            var items = new List<Choice>();
            foreach (object choice in choices)
            {
                string text = Convert.ToString(choice, CultureInfo.InvariantCulture);
                items.Add(new Choice(text, S(prefix + text, text)));
            }
            // v0.6.11: a value of the person's own, and Custom... last, where the schema offers one (SettingsOwn.cs).
            var custom = Map(field, "custom");
            if (custom != null) OwnItems(custom, value, items);
            int index = 0;
            foreach (Choice item in items)
            {
                if (item.Value == value) index = combo.Items.Count;
                combo.Items.Add(item);
            }
            FitChoices(combo);
            if (combo.Items.Count > 0) combo.SelectedIndex = index;
            if (custom != null) Own(combo, field, custom);
            return combo;
        }

        /// As wide as its longest choice in the well's padding, beside the chevron: "Use system setting" is longer
        /// than any choice a drop-down here had before, in every language. Measured again whenever its items change -
        /// a value of the person's own taken with Custom... (TakeOwn) - so it is as wide as the window would draw it
        /// opened with that value stored, never cut off until then.
        private void FitChoices(SoftCombo combo)
        {
            int widest = 0;
            foreach (object item in combo.Items)
                widest = Math.Max(widest, TextRenderer.MeasureText(item.ToString(), Font).Width);
            combo.Width = Math.Max(Px(150), Math.Min(Px(300), widest + Px(Brand.SelectPadLeft + Brand.SelectPadRight + 4)));
        }

        private SoftTextArea TextArea(string text, string name)
        {
            var area = new SoftTextArea();
            area.Dock = DockStyle.Fill;
            area.Margin = Pad(0, 2, 0, 2);
            area.Font = Font;
            area.Box.Font = Font;
            area.Box.Text = text ?? "";
            area.Box.AccessibleName = name;
            area.Box.TextChanged += delegate { SchedulePreview(); };
            return area;
        }

        private Label CountLabel()
        {
            var label = new Label();
            label.AutoSize = true;
            label.ForeColor = Secondary;
            label.Margin = Pad(2, 6, 0, 0);
            return label;
        }

        private Control TextFooter(SoftTextArea area, Label count)
        {
            // A ground in the card's colour, for the Clear button's lift (see Ground).
            var row = new SoftStack();
            row.ColumnCount = 2;
            row.RowCount = 1;
            row.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100f));
            row.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
            row.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            row.AutoSize = true;
            row.AutoSizeMode = AutoSizeMode.GrowAndShrink;
            row.Dock = DockStyle.Fill;
            row.Margin = Pad(0, 0, 0, 4);
            row.BackColor = Card;
            count.Anchor = AnchorStyles.Left | AnchorStyles.Top;
            Button clear = MakeButton(S("custom.clear", "Clear"), false, delegate { area.Box.Clear(); area.Box.Focus(); });
            clear.MinimumSize = new Size(Px(88), Px(34));
            // At the bottom right of its row, as every button at the right of a row is (v0.6.4). The
            // count beside it is one line, shorter than the button, so the row is the button's height.
            clear.Anchor = AnchorStyles.Right | AnchorStyles.Bottom;
            clear.Margin = new Padding(0);
            Pinned(clear, row);
            row.Controls.Add(count, 0, 0);
            row.Controls.Add(clear, 1, 0);
            area.Box.TextChanged += delegate { UpdateCount(area, count); };
            UpdateCount(area, count);
            return row;
        }

        private void UpdateCount(SoftTextArea area, Label count)
        {
            int length = CustomLength(area.Box.Text);
            count.Text = length.ToString(CultureInfo.CurrentCulture) + " / " +
                         MaxCustomLength.ToString(CultureInfo.CurrentCulture);
            count.ForeColor = length > MaxCustomLength ? Palette.Danger : Secondary;
        }

        /// A message's length as the settings layer counts it: Python's len(), in code points,
        /// of the text as it is stored, with Windows line breaks as plain ones. string.Length
        /// counts UTF-16 units, so every emoji counted twice, and 1200 of them showed a red
        /// "2400 / 2000" over a message Save accepts. An unpaired surrogate is one character,
        /// as the U+FFFD it is sent as.
        internal static int CustomLength(string text)
        {
            string stored = (text ?? "").Replace("\r\n", "\n");
            int length = 0;
            for (int i = 0; i < stored.Length; i++)
                if (i == 0 || !char.IsSurrogatePair(stored[i - 1], stored[i])) length++;
            return length;
        }

        /// A message as the settings file stores it: Windows line breaks as plain ones, and an
        /// empty or blank box as "not set", which falls back rather than sending nothing.
        private static string TextJson(string text)
        {
            string plain = (text ?? "").Replace("\r\n", "\n");
            return plain.Trim().Length == 0 ? "null" : Json.Escape(plain);
        }

        private static string FromStored(string text)
        {
            return text == null ? "" : text.Replace("\r\n", "\n").Replace("\n", "\r\n");
        }

        private void SwitchPerReason()
        {
            if (perReasonShown != null) perReasonValues[perReasonShown] = perReasonText.Box.Text;
            var chosen = perReasonCombo.SelectedItem as Choice;
            perReasonShown = chosen == null ? null : chosen.Value;
            string text;
            perReasonText.Box.Text = perReasonShown != null && perReasonValues.TryGetValue(perReasonShown, out text)
                                   ? text : "";
        }

        private string PerReasonValue(string category)
        {
            if (category == perReasonShown && perReasonText != null) return perReasonText.Box.Text;
            string text;
            return perReasonValues.TryGetValue(category, out text) ? text : "";
        }

        private void UpdateContinuationVisibility()
        {
            // Set every time, never only when `Visible` differs: it answers false for anything in a
            // hidden section or page, and the editors are built while theirs is hidden - on idle, or
            // while General is shown. A card told to hide there was left showing under Standard.
            bool custom = styleGroup != null && styleGroup.Value == "custom";
            if (customCard != null) customCard.Visible = custom;
            var mode = modeCombo == null ? null : modeCombo.SelectedItem as Choice;
            bool perReason = custom && mode != null && mode.Value == "per_reason";
            if (perReasonPanel != null) perReasonPanel.Visible = perReason;
        }

        private static string ComboJson(ComboBox combo)
        {
            var chosen = combo == null ? null : combo.SelectedItem as Choice;
            return chosen == null ? "null" : Json.Escape(chosen.Value);
        }

        /// The Preview follows what is on screen, a moment after it stops changing.
        private void SchedulePreview()
        {
            if (previewText == null || auditing) return;
            if (previewTimer == null)
            {
                previewTimer = new Timer();
                previewTimer.Interval = 350;
                previewTimer.Tick += delegate { previewTimer.Stop(); RunPreview(); };
            }
            previewTimer.Stop();
            previewTimer.Start();
        }

        private void RunPreview()
        {
            var reason = previewReason == null ? null : previewReason.SelectedItem as Choice;
            if (reason == null || previewText == null || styleGroup == null) return;
            var payload = new StringBuilder("{\"category\":").Append(Json.Escape(reason.Value)).Append(",\"changes\":{");
            payload.Append("\"interface_language\":").Append(ComboJson(interfaceCombo));
            payload.Append(",\"continuation_language\":").Append(ComboJson(continuationCombo));
            payload.Append(",\"continuation_style\":").Append(Json.Escape(styleGroup.Value ?? "standard"));
            payload.Append(",\"custom_message_mode\":").Append(ComboJson(modeCombo));
            payload.Append(",\"custom_message\":").Append(TextJson(globalText == null ? "" : globalText.Box.Text));
            foreach (string category in reasonOrder)
                payload.Append(',').Append(Json.Escape("custom_message_" + category)).Append(':')
                       .Append(TextJson(PerReasonValue(category)));
            payload.Append("}}");
            int token = ++previewToken;
            string argument = payload.ToString();
            // Not CallAsync: a Preview is not an action, so it neither waits for one nor makes
            // the window's buttons wait for it. Counted from here (PersistentBridge.Queue): the timer
            // that asked for it has stopped, and nothing else says a Preview is coming.
            bridge.Queue(delegate
            {
                Dictionary<string, object> reply = null;
                try { reply = bridge.Call("preview-continuation", argument); }
                catch (Exception) { reply = null; }
                MethodInvoker apply = delegate
                {
                    if (token != previewToken) return;     // a newer Preview is on its way
                    var result = Ok(reply) ? Map(reply, "result") : null;
                    if (result == null)
                    {
                        previewText.Quote = S("preview.unavailable", "Preview is not available right now.");
                        previewSource.Text = "";
                        previewSource.Visible = false;
                        customRefusal.Text = "";
                        customRefusal.Visible = false;
                        return;
                    }
                    previewText.Quote = Str(result, "text") ?? "";
                    string source = Str(result, "source");
                    previewSource.Text = source == null ? "" : S("preview.source." + source, "");
                    previewSource.Visible = previewSource.Text.Length > 0;
                    customRefusal.Text = RefusalText(result);
                    customRefusal.Visible = customRefusal.Text.Length > 0;
                };
                try { if (IsHandleCreated && !IsDisposed) BeginInvoke(apply); }
                catch (Exception) { }
            });
        }

        /// Why a Custom message would be refused, in the window's language.
        private string RefusalText(Dictionary<string, object> result)
        {
            string english = Str(result, "refusal");
            if (english == null) return "";
            string code = Str(result, "refusal_code");
            string reason = code == null ? english
                : S("custom.refusal." + code, english)
                      .Replace("{placeholder}", Str(result, "refusal_detail") ?? "")
                      .Replace("{max}", Mirror.Embed(MaxCustomLength.ToString(CultureInfo.CurrentCulture)));
            return S("custom.refused", "Not saved: {reason}", "reason", reason);
        }

        /// Minimizing stops the halo's timer, and a restore changes neither the dot's state nor
        /// its visibility, the only other things that start it again - so a watcher that was
        /// breathing came back from the taskbar looking stuck. Both raise Resize.
        protected override void OnResize(EventArgs e)
        {
            base.OnResize(e);
            stateDot.Sync();
        }

        private void StatusUnavailable()
        {
            // Held until the next read (ApplyStatus): the clock's Hero would otherwise put an older snapshot's
            // word back within a second, beside words that say the state cannot be read.
            heroHeld = true;
            stateDot.State = "idle";
            lightBefore = "idle";
            TellTaskbar(null, null, 0);
            headline.Text = S("status.unavailable", "Status unavailable");
            detail.Text = S("status.unavailable_detail", "Settings can still be changed and saved");
            // The version is deliberately left as it was: a failed status read is no
            // reason to drop the one field people are asked for when reporting a bug.
            header.Invalidate(true);
        }

        /// The status line, read on a worker. `after` runs on the window's thread once the
        /// line has been written, so a caller with something more specific to say gets the
        /// last word instead of racing the read for it.
        private void RefreshStatusAsync(Action after)
        {
            bridge.Queue(delegate
            {
                Dictionary<string, object> reply = null;
                try { reply = bridge.Call("status", null); }
                catch (Exception) { reply = null; }
                MethodInvoker apply = delegate
                {
                    var status = Ok(reply) ? reply["status"] as Dictionary<string, object> : null;
                    if (status != null)
                        ApplyStatus(status, editors.ContainsKey("__startup") ? editors["__startup"] as CheckBox : null);
                    else StatusUnavailable();
                    if (after != null) after();
                };
                try { if (IsHandleCreated && !IsDisposed) BeginInvoke(apply); }
                catch (Exception) { }
            });
        }

        /// The sign-in switch from a status read that says what Windows holds - the page's own, or the Dashboard's
        /// snapshot (`startup` null) - v0.6.16-beta.3, issue #31: it was read by the page's own read alone, and showed
        /// off where that read failed or had not come back yet. What Windows holds becomes what an edit is measured
        /// from; the switch shows it unless the person has moved it - before any read, or since the last - and a
        /// move is theirs: no read, snapshot or the page's own after a start, takes it back while it is unsaved.
        private void KnowStartup(Dictionary<string, object> status, CheckBox startup)
        {
            if (startup == null) startup = editors.ContainsKey("__startup") ? editors["__startup"] as CheckBox : null;
            object registered = Get(status, "startup_enabled");
            if (startup == null || !(registered is bool)) return;
            bool moved = startup.Checked != startupBaseline;
            // What Windows has is not an edit.
            startupBaseline = (bool)registered;
            if (!moved) startup.Checked = startupBaseline;
            startupKnown = true;
            ShowSaveLook();
        }

        private void ApplyStatus(Dictionary<string, object> status, CheckBox startup)
        {
            // v0.6.24 final (L3): the first state the window shows, for the start's marks.
            if (StartMarks.On && !firstStateMarked)
            {
                firstStateMarked = true;
                StartMarks.Mark("first state");
                StartMarks.Write();
            }
            object running = status["watcher_running"];
            KnowStartup(status, startup);

            // The header (Hero). A read rewrites it, as it always has, over a note or a hold written since the
            // last one. From the status alone until the Dashboard has a snapshot, and from a status read after
            // it (Start watcher, a save), which is newer, until the next one; otherwise UpdateCountdowns is the
            // one place it is decided, from the pending list as well - recovering, due to be checked. Deciding it
            // here too put the coarse state and then the refined one on the dot in the same refresh, and every
            // change restarts the halo: an alarm pulsed again every five seconds, and an arc jumped to its start.
            heroHeld = false;
            heroHead = heroDetail = null;
            heroStatus = snapshot != null && ReferenceEquals(status, Map(snapshot, "status")) ? null : status;
            if (heroStatus != null) Hero(status, null, Now());
            // The taskbar button likewise, by the notification-area icon's rule (TrayActivity).
            if (snapshot == null) TellTaskbar(status, null, Now());
            ShowVersion(versionText, status);
            // v0.6.24-beta.2: Start watcher in the Right now card in Pause's place, while the watcher is off (ShowWatcherAction).
            watcherOff = Equals(running, false);
            ShowWatcherAction();
            FollowWatcher(running);
            ApplyPowerStatus(status);
            ApplyHomesStatus(status);
            header.Invalidate(true);
        }

        /// The version as the tabs' pill (v0.6.24-beta.2; the save bar until then) and Diagnostics show it, with the edition that runs after it (v0.6.11) in the
        /// catalog's word (edition.shown) - since the maintainer's decision of 2026-10-02 as quiet secondary text, smaller and
        /// in the secondary colour, on the version's baseline, with no separator (VersionLabel). A status that names no
        /// edition shows the version alone, as it did before - and since v0.6.14 so does the standard edition, which is
        /// named nowhere beside the version (the maintainer, 2026-10-05); only an advanced one is.
        ///
        /// v0.6.24 (the maintainer, 2026-11-19, "버전 표시에 v 빼고 버전 숫자만 넣자"): the tabs' pill shows the number alone,
        /// "0.6.24" - a screen reader is told "0.6.24 Advanced" (VersionPill.Tell); Diagnostics' Version row keeps its "v".
        private void ShowVersion(VersionLabel label, Dictionary<string, object> status)
        {
            string edition = Str(status, "edition");
            bool named = !string.IsNullOrEmpty(edition) && edition != UnnamedEdition;
            string number = Convert.ToString(Get(status, "version"), CultureInfo.InvariantCulture);
            label.Set(label == versionText ? WithoutPreRelease(number) : "v" + number, named ? S("edition." + edition, edition) : null);
        }

        /// v0.6.27 (the maintainer, 2026-12-05, "앱 내 버전 표기에는 알파랑 베타 쓰는거 빼자 / 알약에서만 빼줘"): the tabs' pill shows
        /// the version without its pre-release part, "0.6.27" for 0.6.27-alpha, -beta and -beta.2 - the whole SemVer part
        /// from the first '-' after X.Y.Z (-rc.1 too). Only the pill: Diagnostics' Version row, the tray, the setup window,
        /// the picker, the logs, About and every answer keep the full version. A version without one, an empty one and a
        /// malformed one (no number before the '-') are returned as they are. It sits in ShowVersion, so the status and
        /// ShowLocalVersion (plugin.json) both show the same number, and the pill's screen-reader name (VersionPill.Tell)
        /// follows what the pill shows.
        internal static string WithoutPreRelease(string version)
        {
            if (string.IsNullOrEmpty(version)) return version;
            int dash = version.IndexOf('-');
            if (dash <= 0) return version;
            for (int i = 0; i < dash; i++)
                if (!(char.IsDigit(version[i]) || version[i] == '.')) return version;
            return version.Substring(0, dash);
        }

        /// v0.6.24 final's live acceptance (J9): the version as this installation's own files say it, on the tabs' pill from
        /// the window's first paint - it came only with the first state, and the tab row changed once after opening. The
        /// version is written in one place, app\.codex-plugin\plugin.json, which config.version reads for the status too;
        /// the edition is what the source tree under it is (InstallerFlow.EditionOfSource). The status writes the same over
        /// it (ShowVersion), and has the last word where they differ. A window with no plugin.json beside it waits for the
        /// status, as before.
        private void ShowLocalVersion(string root)
        {
            try
            {
                if (string.IsNullOrEmpty(root)) return;
                string app = Path.Combine(root, "app");
                string number = InstallerFlow.VersionOf(ReadText(Path.Combine(Path.Combine(app, ".codex-plugin"), "plugin.json")));
                if (string.IsNullOrEmpty(number)) return;
                string edition = InstallerFlow.EditionOfSource(Path.Combine(app, "src")) ?? UnnamedEdition;
                ShowVersion(versionText, new Dictionary<string, object> { { "version", number }, { "edition", edition } });
            }
            catch (Exception) { /* the status names it */ }
        }

        /// The edition whose word stands beside the version nowhere (v0.6.14). The picker's Edition column still names
        /// it, since there the word says which edition a row installs (DashboardVersions.EditionName).
        private const string UnnamedEdition = "standard";

        // The header as Hero last wrote it, and what decides it (ApplyStatus).
        private string heroHead, heroDetail;
        private Dictionary<string, object> heroStatus;
        private bool heroHeld;

        /// The header's light, headline and facts, set together from one reading (v0.6.10). Until v0.6.10 the dot came
        /// from Activity and the headline from the status alone, set in two places, so the two could disagree. The light
        /// is the one rule every header keeps (ActivityWord, HeaderLight: grey for a watcher not known to be running,
        /// amber for one that runs and is not well); the headline and the facts under it are the window's own words, as
        /// they always were - "Watching for interruptions", "Automatic recovery is on · 2 recoveries pending" - except
        /// that the facts never say recovery is on for a watcher that is not well: they name why (Headline, HeroFacts).
        ///
        /// Called every second by UpdateCountdowns, so it writes only what changed: a note written under the
        /// headline since the last read ("Saved.", "It started and stopped again") stays until the next read
        /// rewrites it, as it always did, and a hold (heroHeld: status unavailable, starting the watcher, settings
        /// that could not be read) keeps the whole header until then.
        private void Hero(Dictionary<string, object> status, List<object> pending, double now)
        {
            if (heroHeld) return;
            string word = ActivityWord(status, pending, now);
            // An action in flight, or a card's read (cardReads, v0.6.24), or the window reopening (v0.6.24-beta.3: Reopen).
            string light = BusyLight(HeaderLight(status, pending, word), busy > 0 || cardReads > 0 || reopening);
            string head = Headline(strings, status, pending);
            HeroTold(ref light, ref head);
            stateDot.State = light;
            // v0.6.24-beta.2: the light's sweep as the window opens and as the light turns on (LightRead), from the light the
            // watcher's state gives - not an action's working light over it (BusyLight).
            LightRead(HeaderLight(status, pending, word));
            string facts = string.Join("   ·   ", HeroFacts(strings, status, pending).ToArray());
            if (head == heroHead && facts == heroDetail) return;
            if (head != heroHead) headline.Text = heroHead = head;
            if (facts != heroDetail) detail.Text = heroDetail = facts;
            header.Invalidate(true);
        }

        // ------------------------------------------------------------------ actions
        // Whether the status last read says the watcher is stopped: what the header's Start watcher shows for, and what
        // Diagnostics' watcher button follows (FollowWatcher).
        private bool watcherStopped;

        /// Diagnostics' watcher button follows the watcher's state from the same status the header's Start reads
        /// (ApplyStatus), both ways (v0.6.20 final, the live re-check's finding 4: it kept offering Stop watcher while the
        /// watcher was stopped): Stop watcher while it runs - or is not known to - and Start watcher while it is stopped.
        /// Greyed while an action or the start is in flight (UpdateWatcherButton), as the header's is, while the header's
        /// light shows the work (StartWatcher, BusyLight).
        private void FollowWatcher(object running)
        {
            watcherStopped = Equals(running, false);
            if (stopButton == null) return;
            stopButton.Text = watcherStopped ? S("action.start", "Start watcher") : S("action.stop_watcher", "Stop watcher");
            UpdateWatcherButton();
        }

        /// The button's use: what the header's Start does while the watcher is stopped, Stop watcher's own question and
        /// call while it runs.
        private void WatcherButton()
        {
            if (watcherStopped) StartWatcher();
            else StopWatcher();
        }

        private void UpdateWatcherButton()
        {
            if (stopButton != null) stopButton.Enabled = busy == 0 && !starting;
        }

        private void StartWatcher()
        {
            // Off the UI thread, because the wait is now real.
            //
            // The bridge call blocks until the engine answers, and the engine waits up to
            // 45 seconds for the watcher to become visible (control.WATCHER_START_TIMEOUT), or up to
            // 108 where a choice of Python is recorded (control.start_timeout: the launcher's question
            // and the interpreters' starts on top; the advanced edition's takes 12 to 20). Run on the
            // click handler, that is up to 108 seconds in which this window pumps no messages: Windows
            // paints a grey ghost copy and retitles it
            // "Not Responding" after five. The "Starting the watcher..." headline set
            // just above would never even appear, because the WM_PAINT it queues is not
            // dispatched until the call returns.
            //
            // So the call goes to a worker and the answer comes back through BeginInvoke,
            // which is the only way to touch these controls from off the UI thread. And it
            // is CallOnce (v0.6.23): on the long-lived pipe a wait this long would hold every
            // read the window paints from, and past the pipe's 30 s reply limit the call
            // would be made a second time through the one-shot bridge, starting a second
            // watcher beside the first, which would exit and be reported as a failed start.
            starting = true;
            startButton.Enabled = false;
            UpdateWatcherButton();
            heroHeld = true;                // until the answer is read (ApplyStatus)
            stateDot.State = "checking";    // v0.6.20: the working light while it starts, as the headline says (ApplyStatus puts the read one back)
            headline.Text = S("start.working", "Starting the watcher...");
            detail.Text = S("start.waiting", "Waiting for it to report in");
            header.Invalidate(true);

            System.Threading.ThreadPool.QueueUserWorkItem(delegate
            {
                Dictionary<string, object> response = null;
                Exception failure = null;
                try { response = bridge.CallOnce("start-watcher", null); }
                catch (Exception error) { failure = error; }

                MethodInvoker finish = delegate { StartWatcherFinished(response, failure); };
                try
                {
                    if (IsHandleCreated) BeginInvoke(finish);
                }
                catch (Exception)
                {
                    // The window closed while the watcher was starting. The watcher is
                    // unaffected - it is a detached process - and there is nothing left
                    // to report to.
                }
            });
        }

        private void StartWatcherFinished(Dictionary<string, object> response, Exception failure)
        {
            try
            {
                if (failure != null) throw failure;
                if (!Equals(response["ok"], true))
                    throw new InvalidOperationException((string)response["error"]);
                // No fixed wait any more. The engine waits for the same single-instance
                // mutex probe the status line reads and reports what it saw, so the
                // answer is already known by the time this returns. The old 1200 ms sleep
                // was both slower than an ordinary start - measured at 0.16-0.30 s - and
                // shorter than a slow one, in which case the window showed "not running"
                // for a watcher that was starting perfectly well.
                var result = response.ContainsKey("result")
                           ? response["result"] as Dictionary<string, object> : null;
                string state = result != null && result.ContainsKey("state")
                             ? result["state"] as string : null;
                RefreshStatusAsync(delegate
                {
                    if (state == "running" || state == "already-running") return;
                    // The status line has just been written from the probe, so this
                    // replaces it rather than racing it: the watcher is not running, and
                    // the reason it is not is worth more than the reason a stopped
                    // watcher is normally not running.
                    detail.Text = state == "exited"
                        ? S("start.exited", "It started and stopped again. See the logs in the installation folder.")
                        : S("start.unconfirmed", "Started, but not confirmed running yet");
                    header.Invalidate(true);
                });
            }
            catch (Exception error)
            {
                RefreshStatusAsync(null);
                Tell(S("start.failed", "Could not start the watcher.") + Environment.NewLine +
                     Environment.NewLine + error.Message);
            }
            // Back as SetBusy has it: still greyed while an action is in flight (v0.6.12).
            starting = false;
            startButton.Enabled = busy == 0 && !starting;
            UpdateWatcherButton();
        }

        private void Save()
        {
            Dictionary<string, string> values = EditorValues();
            string changes = ChangesJson(values);
            // Where the keyboard is - on Save, as a rule - before the save takes the buttons away while it runs
            // and Windows moves the keyboard on: where a window this save reopens puts it again.
            string focus = FocusName();

            var chosenLanguage = interfaceCombo == null ? null : interfaceCombo.SelectedItem as Choice;
            string language = chosenLanguage == null ? loadedInterfaceLanguage : chosenLanguage.Value;
            bool languageChanged = language != loadedInterfaceLanguage;
            var motion = editors.ContainsKey("reduce_motion") ? editors["reduce_motion"] as CheckBox : null;

            // The two writes on a worker, in order: the settings, then the sign-in entry.
            // Neither is started until the one before it has been answered, so a failure
            // stops the rest rather than reporting a save that half happened.
            var startup = editors.ContainsKey("__startup") ? editors["__startup"] as CheckBox : null;
            bool startAtSignIn = startup != null && startup.Checked;
            CallAsync("update", changes, delegate(Dictionary<string, object> updated)
            {
                if (!Ok(updated)) { SaveFailed(updated); return; }
                // What is on the page is what is saved, so nothing is left unsaved.
                baseline = values;
                ShowSaveLook();
                var stored = Map(updated, "settings");
                if (stored != null)
                {
                    AdoptSettings(stored);
                    Remember(stored);
                }
                else
                {
                    loadedInterfaceLanguage = language;
                    if (motion != null)
                    {
                        Soft.ReduceMotionSetting = motion.Checked;
                        stateDot.Sync();
                    }
                }
                // This window's own write is not a change made somewhere else.
                settingsStamp = SettingsStamp();
                // The sign-in entry only where the person moved the switch from what a read said Windows holds
                // (v0.6.16-beta.3, issue #31): a Save of something else never writes it - it would remove an entry
                // they kept, or put back one they removed. A move made before any read has worked is read for first
                // (startupKnown); where that read fails too, the entry is left as it is, the move stays unsaved, and
                // the save says so rather than "Saved".
                bool entryUnread = false;
                Action<Dictionary<string, object>> registeredThen = delegate(Dictionary<string, object> registered)
                {
                    if (registered != null && !Ok(registered)) { SaveFailed(registered); return; }
                    if (registered != null) startupBaseline = startAtSignIn;
                    ShowSaveLook();
                    // A new Interface language or theme: the window reopens in it, where it is.
                    reopenFocus = focus;
                    CheckReopen(false);
                    reopenFocus = null;
                    // Said by this window only if it stays.
                    HoldForReopen(delegate
                    {
                        RefreshStatusAsync(delegate
                        {
                            // A new interface language this window could not reopen in reaches it the next
                            // time it opens; saying so is better than a window that half changes.
                            detail.Text = entryUnread
                                ? S("settings.startup_unchecked", "Saved, except Run at Windows sign-in: what Windows holds could not be read, so it was left as it is. Save again in a moment.")
                                : languageChanged
                                ? S("settings.language_changed", "Language changed. Anything already open changes the next time it opens.")
                                : S("settings.saved", "Saved. The watcher uses these from its next check.");
                            header.Invalidate(true);
                        });
                    });
                };
                Action decide = delegate
                {
                    if (startup != null && startupKnown && startAtSignIn != startupBaseline)
                    {
                        // v0.6.17: a window that stayed inside another app's private view would write or remove the
                        // sign-in entry where Windows never reads it (HostApp.StuckInside), as Repair would. It says
                        // so as Repair does, and the switch goes back to what Windows holds.
                        if (RefusedInside())
                        {
                            startup.Checked = startupBaseline;
                            registeredThen(null);
                            return;
                        }
                        CallAsync("startup", "{\"enabled\":" + (startAtSignIn ? "true" : "false") + "}", registeredThen);
                    }
                    else registeredThen(null);
                };
                if (startup == null || startupKnown || startAtSignIn == startupBaseline) { decide(); return; }
                CallAsync("status", null, delegate(Dictionary<string, object> reply)
                {
                    var status = Ok(reply) ? Map(reply, "status") : null;
                    if (status != null) KnowStartup(status, startup);
                    entryUnread = !startupKnown;
                    decide();
                });
            });
        }

        private void SaveFailed(Dictionary<string, object> reply)
        {
            Tell(S("settings.save_failed", "Could not save.") + Environment.NewLine + Environment.NewLine +
                 Convert.ToString(Get(reply, "error"), CultureInfo.InvariantCulture));
        }

        private void RestoreDefaults()
        {
            if (!ConfirmCarefully(S("settings.confirm_restore", "Reset every setting to its recommended value?"),
                         S("action.restore", "Restore defaults"))) return;
            CallAsync("defaults", null, delegate(Dictionary<string, object> reply)
            {
                if (Ok(reply)) { Reload(); return; }
                Tell(S("settings.restore_failed", "Could not restore defaults.") + Environment.NewLine +
                     Environment.NewLine + Convert.ToString(Get(reply, "error"), CultureInfo.InvariantCulture));
            });
        }
    }
}
