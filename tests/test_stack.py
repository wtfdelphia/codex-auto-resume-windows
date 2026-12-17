"""Where every module goes when the core is Rust, and what may call what once it is.

`docs/ROADMAP.md` names the stack v0.6.27 is planned to arrive at: the Windows interface in
C# and the core in Rust, in eight parts -

    Watcher · Recovery engine · Classifier / Policy · State machine ·
    Scheduler / Reconciliation · Persistence · Codex adapters · Control / MCP backend

and the rule for getting there is "replace the implementation, not the behavior". That rule is
only keepable if each part's behaviour is in one place first. A module that does two parts' work
has to be read twice, ported twice and kept in step twice, and the second port is where the
behaviour quietly changes.

So this places every module on exactly one item, and holds the placement three ways:

  * `HOMELESS` - items with no package of their own. Every one is a port that would begin by
    gathering code out of several files.
  * `STRADDLING` - packages whose modules are not all one item.
  * `DOUBLE` - single modules that do two items' work, each with what the second half is.

All three only shrink. An entry that no longer holds fails, the same discipline
`tests/test_layers.py` uses for its exceptions, so the lists cannot go stale while the tree
moves under them. And `EDGES` is the crate graph: which item may call which, as the imports
actually run today. A call this file does not allow is a call the Rust side would have to
invent an interface for, found here rather than during the port.

This is not `test_layers.py` a second time. Layers are about direction - nothing may call
upwards - and hold today. Items are about ownership: which binary this code ends up inside.
A module can sit in the right layer and still belong to two items, and `windows.py` did.
"""
from __future__ import annotations

import ast
from pathlib import Path
import sys
import unittest

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import srcscan  # noqa: E402

PACKAGE = srcscan.PACKAGE

# The Rust core, as the roadmap names its parts.
RUST = ("watcher", "engine", "policy", "machine", "scheduler", "store", "codex", "control")
# The Windows interface, which stays native and becomes C#.
NATIVE = ("tray", "popup", "notifications")
# What is neither: the words, the palette, the platform calls and the deployment helpers. Each
# is either generated into both sides already, or a thin wrapper over something the host has.
SHARED = ("words", "brand", "platform", "config")

ITEMS = RUST + NATIVE + SHARED


def _q(name: str) -> str:
    # "" is the package itself; `auto_resume` is the command's entry script, which sits beside
    # the package rather than inside it and is named as it is spelled.
    return PACKAGE if name == "" else name if name == "auto_resume" else PACKAGE + "." + name


# Every module, placed. A new module is given an item here before anything else.
ITEM = {_q(name): item for item, names in {
    "watcher": ("app", "runtime", "runtime.app", "runtime.loop", "runtime.toasts",
                # v0.6.11: the watcher's side of sleep and of keeping this PC awake.
                "runtime.waking",
                # and of its own memory, how it ended and the status file.
                "runtime.health",
                # v0.6.12: and of the power action after usage-limit recoveries.
                "runtime.afterwork",
                # v0.6.15-beta: the other Codex homes a watcher holds.
                "runtime.homes",
                # v0.6.18: what an update set aside and could not delete, swept as it starts - and, v0.6.24, from the
                # Dashboard's bridge too, so beside the package rather than in runtime/.
                "setaside",
                # v0.6.23: the notices an edition's plug adds, out of runtime/app.py.
                "runtime.plugnotices",
                # v0.6.16-beta.3: its own decisions asked on request, for Diagnostics' check (issue #27).
                "checkup",
                # v0.6.16: and its own rules asked again of every waiting recovery, for Rescan and reconcile (issue #39).
                "rescan"),
    "engine": ("engine", "engine.announce", "engine.detect", "engine.dispatch", "engine.freshness",
               "engine.options", "engine.outcome",
               # v0.6.11: the waits and the two guards, as the engine asks them.
               "engine.guard",
               # and the needs-you notices, as the engine raises them.
               "engine.notices",
               # and how a continuation is carried and proven, and the last look before it goes.
               "engine.delivery",
               # v0.6.14: what the edition's plug may relax, within core's own bounds.
               "engine.relaxed",
               # and an uncertain continuation sent once more, where the plug asks and core may.
               "engine.resend",
               # and records of the edition's own, tried like core's.
               "engine.plugrecords",
               # v0.6.15-beta: several sends waiting for their receipts at once, on workers.
               "engine.launches",
               # and a continuation queued for when its conversation is opened (P16's QUEUE_FOR_OPEN).
               "engine.foropen",
               # fork relay mode: paused goals on loaded conversations set active again.
               "engine.relaygoals",
               # v0.6.16-beta.3: the store as a plug is shown it, off options.py's page.
               "engine.storeview",
               # v0.6.16-beta.4: a route the plug names for a conversation not held (P16), out of engine/delivery.py.
               "engine.routes",
               # and which conversations besides the app's are watched (P18), one sent to another session (P16),
               # and a full context window's compaction turns.
               "engine.kinds", "engine.tosession", "engine.compaction", "engine.recordchannel",
               # v0.6.26: whether recovery cannot work here, judged of the watcher's own looks - pure.
               "engine.impossible"),
    "policy": ("failures", "reasons", "settings", "settings_schema", "continuation", "openstate", "domain.gates",
               # what may be done at a tier, and with whose word: policy, not registry data
               "compat.permits",
               # v0.6.11: what an edition may change about a decision, and which edition this
               # is - the "under which edition" of HOMELESS below, in code
               "domain.plug", "edition",
               # v0.6.14: what core holds of a channel, a route and an errand a plug names.
               "domain.plughands",
               # v0.6.16-beta.4: the plug interface's own words.
               "domain.plugwords",
               # v0.6.11: quiet hours and a postponement's times - when, by the local clock - and
               # which projects may resume without a person; the retry ladders, which a person
               # chooses; and the two guards that may hold a waiting recovery.
               "quiet", "projects", "ladder", "guards",
               # v0.6.11: what an administrator's policy keys hold, and how they hold the settings.
               "managed",
               # and which needs-you notices are raised, and after how long a turn has stopped moving.
               "needsyou",
               # and what a long sleep holds, how long this PC is kept awake, and waiting for the internet.
               "power",
               # and the watcher's memory guard, and the status file for other tools.
               "memguard", "statusfile",
               # and Show me what happens: the made-up task both surfaces take the demo from.
               "demo",
               # and a value of a person's own beside a drop-down's choices, which the settings coerce with.
               "ownvalues",
               # v0.6.12: when the power action after usage-limit recoveries may act, which a person arms.
               "poweraction",
               # v0.6.15-beta: the Codex homes a watcher is set to watch, as Settings keep them.
               "homes",
               # v0.6.18: and a Codex home this PC's Codex uses that is not watched yet, offered in the Dashboard.
               "homefind",
               # v0.6.16: the kinds of notice a person can keep on screen until clicked, and an edition's.
               "notice_kinds"),
    "machine": ("machine", "domain", "domain.errors", "domain.ids", "domain.public",
                "domain.states", "domain.vocabulary",
                # v0.6.11: the registry's vocabularies, out of domain/vocabulary.py.
                "domain.compat_vocabulary",
                # and what a usage reading keeps of Codex's reply.
                "domain.usage",
                # v0.6.12: the power action's words, out of domain/vocabulary.py.
                "domain.power_vocabulary",
                # v0.6.15-beta: the reasons and a Codex home's states, out of it too.
                "domain.reason_vocabulary",
                # v0.6.16-beta.3: why a failed turn was not taken up, as codes (issue #27).
                "domain.skips"),
    "scheduler": ("engine.reconcile",),
    "store": ("store", "store.actions", "store.claims", "store.columns", "store.downgrade",
              "store.errors", "store.journal", "store.legacy", "store.migrations", "store.policy",
              "store.records", "store.reporting", "store.schema", "store.session",
              "store.validate", "store.watcher",
              # v0.6.11: the claim ledger's machinery (P11), out of store/claims.py.
              "store.ledger",
              # and a needs-you notice, raised once.
              "store.notices",
              # v0.6.14: the edition's plug's own work, claimed and guarded as core's is.
              "store.plugclaims",
              # and a record made later, held and let go, out of store/actions.py.
              "store.schedule"),
    "codex": ("codex", "codex.appserver", "codex.errors", "codex.history", "codex.labels",
              "codex.pairing", "codex.paths", "codex.payload", "codex.schema", "codex.transport",
              "codex.usage", "codex.values", "compat", "compatio", "windows",
              # fork relay mode: the goals database, read-only.
              "codex.goals",
              "compat.model", "compat.standing", "compat.report", "compat.files", "compat.cache", "compat.probes", "compat.views", "compat.evaluator",
              # v0.6.10: what others report, read beside the registry and never by it.
              "compat.reported",
              # v0.6.11: a conversation's folder's git HEAD, as a digest.
              "codex.workspace",
              # v0.6.16-beta.3: a conversation's rollout file, read no further than needed (issue #30),
              # and the ids a split conversation has had, remembered.
              "codex.rollout", "codex.chains",
              # v0.6.16-beta.4: which kinds of conversation are taken up (P18), pure.
              "codex.eligibility",
              # v0.6.26: the Codex app's process layout counted by role, and the watcher's look when it changes.
              "codex.layout"),
    "control": ("control", "control.actions", "control.codexstart", "control.errors",
                "control.layer", "control.policy", "control.preview", "control.records",
                "control.seen", "control.state", "control.watcher", "control.wire",
                # v0.6.11: Diagnostics' own tools.
                "control.tools",
                # v0.6.12: the power action's file.
                "control.poweraction",
                # v0.6.16-beta.3: the words for this time, in a file of their own beside the state, as that one is.
                "oncewords",
                "auto_resume", "cli", "controlcli", "diagnostics",
                # v0.6.19: this PC's own compatibility report, which Diagnostics shows and the export carries.
                "ownreport", "ownreport.document", "ownreport.evidence", "ownreport.reading",
                "commands", "commands.base", "commands.install", "commands.records",
                "commands.status", "commands.watcher",
                "mcp", "mcp.panel", "mcp.server", "mcp.tools", "mcpserver"),
    "tray": ("ui", "ui.tray", "ui.tray.animation", "ui.tray.cards", "ui.tray.clicks",
             "ui.tray.dashboard", "ui.tray.icon", "ui.tray.menu", "ui.tray.model",
             "ui.tray.motion", "ui.tray.stored", "ui.tray.win32", "ui.tray.words", "tray_place",
             # v0.6.24: the icon's own tooltip card - its plan and its window.
             "ui.tray.tipplan", "ui.tray.tipcard"),
    "popup": ("ui.popup", "ui.popup.elevation", "ui.popup.fonts", "ui.popup.gdiplus",
              "ui.popup.layout", "ui.popup.model", "ui.popup.motion", "ui.popup.placement",
              "ui.popup.renderer", "ui.popup.theme", "ui.popup.win32", "ui.popup.window",
              "ui.popup.words", "ui.popup.messages",
              # v0.6.11: what a screen reader is told of the popup, and asks of it.
              "ui.popup.access",
              # v0.6.20: the icon's right-click menu, drawn by the popup's renderer.
              "ui.popup.menuplan", "ui.popup.menuwindow", "ui.popup.hidden",
              # v0.6.24: the window that is the card, and its shadow below it.
              "ui.popup.layers",
              # v0.6.24: the status light, out of the renderer.
              "ui.popup.light"),
    "notifications": ("notice_card", "notice_presence", "notice_window", "notifier", "notify",
                      # v0.6.23: the buttons' URIs and the handover to the card host, out of notify and notifier.
                      "notice_uris", "notice_inbox",
                      # v0.6.18: the Codex app's link to one conversation, and opening it, out of notify.
                      "codex_link",
                      "ui.card", "ui.card.win32", "ui.card.surfaces", "ui.card.card", "ui.card.stack"),
    "words": ("l10n", "messages", "interface", "ui.words"),
    "brand": ("brand", "brand.checkbox", "brand.colour", "brand.css", "brand.design", "brand.elevation",
              "brand.days", "brand.light", "brand.mark", "brand.motion", "brand.scale", "brand.shape", "brand.tokens"),
    "platform": ("win", "win.dll", "win.homelock", "win.inventory", "win.kernel", "win.sync",
                 # v0.6.11: the administrator's policy keys, read from the registry.
                 "win.policykeys",
                 # v0.6.18: and the account's own CODEX_HOME, read from the registry.
                 "win.userenv",
                 # and what Windows says of power and of the internet, and the one power request.
                 "win.power", "win.network",
                 # and what it says of the watcher's own process and of this sign-in.
                 "win.ownprocess",
                 # and who it lets open the state folder.
                 "win.acl",
                 # and the text size it is set to, and the face its interface is set in.
                 "win.textsize", "win.typeface",
                 # v0.6.12: the power action's calls: offering, who is here, and doing it.
                 "win.powerdown",
                 # v0.6.15-beta: which folder a path names, whatever its spelling.
                 "win.folderid",
                 # v0.6.20 (#55): asking the settings window that is open to come forward on a page.
                 "win.handover",
                 # v0.6.21 (#58): who signed a file, as Windows judges its signature.
                 "win.authenticode",
                 "pwsh", "shortcut", "startup", "addremove",
                 # v0.6.23: which Python an installation runs under: the record's reader.
                 "chosen_runtime"),
    "config": ("", "config", "logbook"),
}.items() for name in names}


# Items with no package of their own: their code is spread over modules placed elsewhere, so
# the port begins by gathering it. Only shrinks.
HOMELESS = {
    "engine": "engine/ is the recovery engine's in every file but one, and that one is the "
              "scheduler's - so taking the package takes two items, and the engine has no "
              "package that is only its own",
    "scheduler": "engine/reconcile.py is what became of a send; the backoff ladders, the poll "
                 "intervals, the due times and the cooldowns are in engine/, domain/ and "
                 "settings.py, and no file gathers them",
    "policy": "failures.py classifies and reasons.py names, but what may be sent, when, and "
              "under which edition is decided across settings.py, control/policy.py and the "
              "domain/gates.py",
    "machine": "domain/ is the state machine in every file but one, and that one - the gates "
               "a record passes before anything is sent - is the classifier's; so taking the "
               "package takes two items",
}

# Packages whose modules are not all one item. Only shrinks.
STRADDLING = {
    "compat": "compat/permits.py is the classifier's policy - what may be done at a tier - and "
              "every other file of it is the registry the Codex adapter reads",
    "domain": "domain/gates.py is the classifier's policy, not the state machine's",
    "engine": "engine/reconcile.py is the scheduler's, not the recovery engine's",
    "ui": "ui/ holds the icon and the popup, which are two of the C# side's parts, and "
          "ui/words.py, which is neither",
}

# Single modules doing two items' work, and what the second half is. Only shrinks.
DOUBLE = {
}


def short(name: str) -> str:
    if name.startswith(PACKAGE + "."):
        return name[len(PACKAGE) + 1:]
    return "" if name == PACKAGE else name


def packages() -> dict:
    """Every package under the product, by dotted name, to the items its modules are on.

    A package is any name another module is written inside: `ui`, `ui.popup`, `store`. Asked at
    every depth rather than only at the top, because `ui/` holds two of the C# side's parts and
    `ui/popup/` holds one - so the popup has a home and `ui` is a straddle, which is both true.
    """
    found = {}
    names = [short(module) for module in ITEM if short(module)]
    for name in names:
        for other in names:
            if other.startswith(name + "."):
                found.setdefault(name, set()).add(ITEM[_q(other)])
                found[name].add(ITEM[_q(name)])
    return found


def edges() -> dict:
    """(item, item) -> the module edges that make it, for every import this product runs."""
    found: dict = {}
    for module, path in srcscan.modules().items():
        for entry in srcscan.imports(path):
            if not entry.internal or entry.target not in srcscan.modules() or entry.target == module:
                continue
            pair = (ITEM.get(module), ITEM.get(entry.target))
            if pair[0] is None or pair[1] is None or pair[0] == pair[1]:
                continue
            found.setdefault(pair, set()).add((short(module), short(entry.target)))
    return found


# Which item calls which, as the imports run today. Read as the crate graph the Rust side would
# be built with: an edge here is an interface that has to exist across a binary boundary. The
# list holds both ways - a call it does not allow fails, and an edge nothing makes any more
# fails too, so it says what the tree is rather than what it once was.
EDGES = {
    ("watcher", "codex"), ("watcher", "config"), ("watcher", "control"), ("watcher", "engine"),
    ("watcher", "notifications"), ("watcher", "policy"), ("watcher", "popup"),
    ("watcher", "store"), ("watcher", "tray"), ("watcher", "words"),
    # v0.6.11: runtime/app.py holds the edition's plug, and domain/plug.py - policy's - is reached
    # through the domain package, which is the machine's.
    ("watcher", "machine"),
    # v0.6.11: the watcher holds this PC's keep-awake request and listens for it waking, and hands
    # the engine the question about the internet (win/power.py, win/network.py).
    ("watcher", "platform"),

    ("engine", "codex"), ("engine", "machine"), ("engine", "policy"), ("engine", "scheduler"),
    ("engine", "words"),

    ("scheduler", "machine"), ("scheduler", "policy"),

    ("policy", "codex"), ("policy", "machine"), ("policy", "store"), ("policy", "words"),

    ("machine", "policy"),

    ("store", "machine"), ("store", "policy"),

    # v0.6.10-alpha: windows.py was both of these, so this call was inside one module and
    # invisible. Splitting it is what made the adapter's use of the platform an edge.
    ("codex", "config"), ("codex", "machine"), ("codex", "platform"), ("codex", "policy"),

    ("control", "brand"), ("control", "codex"), ("control", "config"), ("control", "machine"),
    ("control", "notifications"), ("control", "platform"), ("control", "policy"),
    ("control", "store"), ("control", "tray"), ("control", "watcher"), ("control", "words"),

    ("tray", "brand"), ("tray", "machine"), ("tray", "notifications"), ("tray", "platform"),
    ("tray", "popup"), ("tray", "words"),

    ("popup", "brand"), ("popup", "machine"), ("popup", "platform"), ("popup", "policy"),
    ("popup", "words"),

    ("notifications", "brand"), ("notifications", "machine"), ("notifications", "platform"),
    ("notifications", "policy"), ("notifications", "popup"), ("notifications", "tray"),
    ("notifications", "words"),

    ("words", "machine"),

    # The one refusal both the adapter and the platform under it raise, which carries a static
    # reason code and is therefore a domain value.
    ("platform", "machine"),

    ("config", "machine"), ("config", "policy"),
}

# The edges above that the port must not carry across, and what each one is. An edge that is
# gone fails this test, so the list only shrinks - the same discipline as HOMELESS above.
UNWANTED = {
    ("machine", "policy"): "the `machine` front re-exports domain/gates.py, so the name that "
                           "means the state machine hands out the classifier's gates too; it is "
                           "what is left of machine.py having been both",
    ("config", "machine"): "logbook.py reads domain.ids and machine to write a reason code; the "
                           "log is below everything and should be handed the words",
    ("config", "policy"): "config.py reads settings for the home directory, which is the one "
                          "setting that has to be known before settings can be loaded",
    ("watcher", "popup"): "app.py builds the popup's model to decide whether a card is worth "
                          "raising - a C#-side question answered on the Rust side",
    ("notifications", "tray"): "the card is hosted on the icon's thread, so the two Windows "
                               "surfaces know about each other; both are C#'s",
    ("control", "watcher"): "the command line runs every command through the watcher's App - "
                            "commands/base.py builds it - and takes its exit codes from there, so "
                            "the command line, placed on control, reaches the composition root",
    ("control", "tray"): "commands/watcher.py's `activate` opens the Dashboard through the icon's "
                         "helper (ui.tray), for a click on a notification",
    ("control", "notifications"): "commands/watcher.py parses a toast's activation and "
                                  "commands/install.py registers the notification protocol, both "
                                  "through notify",
}


class PlacementTests(unittest.TestCase):
    def test_every_module_is_on_one_item(self):
        modules = set(srcscan.modules())
        self.assertEqual(sorted(short(name) for name in modules - set(ITEM)), [],
                         "place the new module on a stack item")
        self.assertEqual(sorted(short(name) for name in set(ITEM) - modules), [],
                         "the table names a module that is gone")

    def test_every_item_is_one_the_roadmap_names(self):
        self.assertEqual(sorted(set(ITEM.values())), sorted(ITEMS),
                         "an item nothing is placed on, or one the roadmap does not name")

    def test_the_items_with_no_package_are_the_listed_ones(self):
        """A package is an item's home only when every module in it is that item's.

        `engine/` is not the scheduler's home although `engine/reconcile.py` is the scheduler's:
        a port that took the package would take the recovery engine with it.
        """
        homed = {items.copy().pop() for items in packages().values() if len(items) == 1}
        homeless = sorted(set(RUST + NATIVE) - homed)
        self.assertEqual(homeless, sorted(HOMELESS),
                         "an item gained or lost a package of its own; update HOMELESS")

    def test_the_packages_that_straddle_are_the_listed_ones(self):
        straddling = sorted(name for name, items in packages().items() if len(items) > 1)
        self.assertEqual(straddling, sorted(STRADDLING),
                         "a package gained or lost a second item; update STRADDLING")

    def test_each_module_said_to_do_two_items_work_is_still_there(self):
        """And still holds code. A module split into a front keeps its name and holds nothing,
        so an entry for it would go on claiming a straddle that is gone - which is how
        `machine` stayed on this list for a commit after domain/ took it apart."""
        modules = {short(name) for name in srcscan.modules()}
        for name in sorted(DOUBLE):
            with self.subTest(name):
                self.assertIn(name, modules, "DOUBLE names a module that is gone")
                tree = srcscan.package_asts()[srcscan.modules()[_q(name)]]
                self.assertTrue(any(isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                                                      ast.ClassDef)) for node in tree.body),
                                "DOUBLE names a module that is only a front now")


class CrateGraphTests(unittest.TestCase):
    def test_no_item_calls_one_this_file_does_not_allow(self):
        found = edges()
        unexpected = sorted(pair for pair in found if pair not in EDGES)
        detail = "\n".join(
            "%s -> %s: %s" % (a, b, ", ".join("%s -> %s" % edge for edge in sorted(found[(a, b)])[:4]))
            for a, b in unexpected)
        self.assertEqual(unexpected, [], "a call across items that no crate edge allows\n" + detail)

    def test_every_allowed_call_is_one_that_happens(self):
        """An edge nothing makes is an interface the port would build and nobody would use."""
        found = set(edges())
        self.assertEqual(sorted(EDGES - found), [],
                         "EDGES allows a call nothing makes any more")

    def test_the_edges_the_port_must_not_carry_are_the_listed_ones(self):
        found = set(edges())
        self.assertEqual(sorted(set(UNWANTED) - found), [],
                         "an unwanted edge is gone; take it off UNWANTED")
        for pair in sorted(UNWANTED):
            with self.subTest("%s -> %s" % pair):
                self.assertIn(pair, EDGES, "an unwanted edge must be an edge")

    def test_persistence_calls_nothing_that_is_not_the_domain(self):
        """The one item with a clean boundary today, and the shape every other one is aimed at.

        `policy` here is `settings`, for the one value the store is given rather than told: how
        long a claim may be held. `machine` is the states themselves.
        """
        called = {pair[1] for pair in edges() if pair[0] == "store"}
        self.assertEqual(sorted(called), ["machine", "policy"],
                         "the store reached past the domain")


if __name__ == "__main__":
    unittest.main()
