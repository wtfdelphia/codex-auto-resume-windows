"""Where every module of car-adv goes when the advanced crate is split (D19; Integration 14, S7.3d2's "Left 8").

D19 gives the alpha one advanced crate, car-adv, and splits it at the v0.6.27 final's Rust-native step "after a
placement test for advanced/src exists". `test_advanced_stack.py` is that test for the Python package: every module on
one of eleven items (nine crates, `retired`, `tooling`), the edges among them and the one cycle. The split is of the
Rust crate, so this places car-adv's own modules on the same items and holds the edges its `crate::` and `super::` paths
make - the list the final's split starts from:

  * a module is placed by the Python module of its path (`state::py` by `state`, `engine::usage` by `engine.usage`,
    the longest that exists), else by `PLACED` - the port's own modules, which have no Python twin (the plug's entry
    points in `product`, the generated tables, the measurement harness's parts). Every module is on exactly one item;
    an entry of PLACED that the Python placement could give, or that names no module, fails.
  * `PORT_EDGES` - the item edges the Rust paths make that the Python imports do not (test_advanced_stack.EDGES), each
    with what makes it. Only shrinks: an entry that is no longer an edge, or that the Python graph has, fails. Every
    other Rust edge is one of the Python graph's.

Nothing is built or imported; the sources are read as text, comments and a file's `#[cfg(test)] mod` left out.
"""
from __future__ import annotations

from collections import defaultdict
import importlib.util
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[2]
CRATE = ROOT / "advanced" / "rust" / "crates" / "car-adv" / "src"


def _stack():
    spec = importlib.util.spec_from_file_location("advanced_stack_for_rust",
                                                  Path(__file__).with_name("test_advanced_stack.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


STACK = _stack()
MACHINE, PLATFORM, CODEX, COURIER, STORE, ENGINE, HOOK, CONTROL, POLICY, RETIRED, TOOLING = (
    STACK.MACHINE, STACK.PLATFORM, STACK.CODEX, STACK.COURIER, STACK.STORE, STACK.ENGINE, STACK.HOOK, STACK.CONTROL,
    STACK.POLICY, STACK.RETIRED, STACK.TOOLING)

# The port's own modules: no Python module of their path.
PLACED = {
    # the capability's code, its make table and the two codes the table names (plug.py's hooks and registry's makes)
    "capabilities": ENGINE, "capabilities::report": ENGINE, "capabilities::stophook": ENGINE,
    # seat proxy5h: the test seam a code's own method asks first (a test's patch.object of the reference's class
    # method; the product installs none) - beside the capabilities whose codes ask it (engine::anchor's WindowAnchor)
    "capabilities::replaced": ENGINE,
    # arming.py's own: the compatibility views it asks for and the seams it reaches the rest through
    "compat_views": POLICY, "seam": POLICY,
    # the foundations: Python's JSON and time, the seats' edges (seam_p7), the scratch-root guard
    "jsonx": MACHINE, "pytime": MACHINE, "seam_p7": MACHINE, "testguard": MACHINE,
    # tables generated from the tag at build time, beside the module each feeds
    "vocabulary_gen": MACHINE, "measured_gen": POLICY, "registry_gen": POLICY, "standards_gen": POLICY,
    "statement_gen": POLICY,
    # measure.py's probes, split by the port into files of their own
    "measure_accounts": TOOLING, "measure_held": TOOLING, "measure_history": TOOLING, "measure_looks": TOOLING,
    "measure_scratch": TOOLING, "measure_stage4": TOOLING, "measure_usage": TOOLING,
    # seat b3int (I15 split): measure_history.rs's line and token readers, a child of it (`#[path] mod tokens`)
    "measure_history_tokens": TOOLING,
    # seat O3: evidence.rs's prerequisite rows, a test-only file of its own (`#[cfg(test)] #[path] mod o3_rows`) -
    # beside evidence, on the item the Python placement gives evidence.py
    "evidence_o3": TOOLING,
    # seat b3int (I15 split): evidence_o3's rows of measure_accounts and measure_held, test-only children of it
    # (`#[path] mod`) that bring evidence_o3.rs under its pin - beside it, on its item
    "evidence_o3_accounts": TOOLING, "evidence_o3_held": TOOLING,
    # seat a1b17: measure.rs's m2b-try tests, moved unchanged to a test-only file of its own (`#[cfg(test)] #[path] mod`) -
    # beside measure, on the item the Python placement gives measure.py
    "measure_try_tests": TOOLING,
    # seat goalback: m2b-try's release tests (beta.2's L2, finding A), a test-only child of measure_try_tests
    # (`#[cfg(test)]`, `#[path] mod goalback`) that keeps that file under I15's 700 lines - beside it, on its item
    "measure_try_goalback_tests": TOOLING,
    # seat b3int (I15 split): measure.rs's audit M2b tests (seat fixb's F21/F22), moved unchanged to a test-only file
    # of their own (`#[cfg(test)] #[path] mod audit_m2b_tests`, `#![cfg(test)]`) as the m2b-try tests were
    "measure_audit_m2b_tests": TOOLING,
    # seat nu-b: arming.rs's NU9 tests and compatdata.rs's NU7 tests, test-only files of their own (`#[cfg(test)]
    # #[path] mod`): the NU9 tests beside arming, on the item the Python placement gives arming.py; the NU7 tests read
    # back engine::localproof's store, which compatdata itself never reaches, so they sit on the tooling item (as
    # evidence_o3) rather than give codex an edge to the engine
    "arming_nu9_tests": POLICY, "compatdata_nu7_tests": TOOLING,
    # seat nur (merged with nufix): arming.rs's NUR reproductions, a test-only file beside arming as the NU9 tests are
    "arming_nur_tests": POLICY,
    # seat localproof (9c266e8f0, I15 split): arming.rs's reads of engine::localproof for a surface (Diagnostics'
    # local_proof rows), a child of it (`#[path] mod localproof_view`) - beside arming, on the item the Python
    # placement gives arming.py
    "arming_localproof": POLICY,
    # seat nu11p (eec9034c9): the MQR probe (`measure::route`), measure.rs's probe split out like the other measure_*
    # files; it asks the vocabulary, the policy's registry and the autocheck's schema judging, and writes evidence's file
    "measure_route": TOOLING,
    # seat b3int (I15 split): measure_route.rs's R4/R4b refused adds, a child of it (`#[path] mod refusals`)
    "measure_route_refusals": TOOLING,
    # seat mqrdisp (2026-12-10): MQR's one send through Engine::dispatch_measurement, a child of it (`#[path] mod send`)
    "measure_route_send": TOOLING,
    # the installed edition's entry points (S7.3d): edition.load, the plug's options and edges, each role's live world
    "product": ENGINE, "product::edges": ENGINE, "product::world": ENGINE, "product::worlds": ENGINE,
    # seat smallbeh (b8b766f35): product's source-tree tests, a test-only file of their own (`#[cfg(test)] #[path] mod
    # source_tree_tests`) that keeps product/mod.rs under its pin - beside product, on its item
    "product::source_tree_tests": ENGINE,
    "product::courier": COURIER, "product::hook": HOOK, "product::surfaces": CONTROL, "product::measuring": TOOLING,
    # seat b3int (I15 split): product::measuring's MSWAP hand, a child of it
    "product::measuring::mswap": TOOLING,
    # seat page: the test seam control::steer and control::sendnow ask first (a test's patch of steer.latest_status or
    # sendnow.wake, while car-adv answers the page's bridge; the product installs none) - beside its only two callers
    "asked": CONTROL,
    # seat advmem: the soak's look at what the runtime and its codes hold (feature `soak-probe`, never in a shipped
    # build), asked by the plug - beside the runtime it reads
    "memprobe": ENGINE,
}

# Item edges the Rust paths make that the Python imports do not: (from, to) -> what makes it.
PORT_EDGES = {
    (COURIER, STORE): "the courier's modules (api, channels, feed, keep, launch, main, outbox, resident, telegram) open "
                      "their rows through state's session, sql and py helpers; the Python courier imports no state module",
    # seat auditfix (c98a091aa, AUDIT-LEFT W2), found by seat b3int's merge: the one-turn session waits on Codex outside
    # the runtime's Gil, as CPython lets the GIL go while subprocess and a pipe wait
    (CODEX, ENGINE): "codex::session lets the advanced runtime's Gil go (runtime::outside_the_gil) while it starts and "
                     "waits on Codex's server",
    (COURIER, HOOK): "product::courier (the courier role's live world) reads product::hook's live hands",
    (CONTROL, TOOLING): "surfaces and product::surfaces run the card's measurement (measure, product::measuring) "
                        "themselves; in the Python only the engine's runtime imports measure",
    (HOOK, PLATFORM): "product::hook (the Stop hook's live hands) reads credentials' Credential Manager",
    (PLATFORM, POLICY): "credentials' Secrets take the registry (`Secrets(registry, backend)`), as the reference's "
                        "credentials.py is handed it",
    (PLATFORM, STORE): "credentials read the state's accounts seam (state::seam)",
    (TOOLING, HOOK): "product::measuring's Stop-hook hand writes hook::format's line (M4's note)",
}

CRATE_PATH = re.compile(r"\bcrate::((?:[a-z_][a-z0-9_]*::)*[a-z_][a-z0-9_]*)")
SUPER_PATH = re.compile(r"(?<![A-Za-z0-9_:])((?:super::)+)((?:[a-z_][a-z0-9_]*::)*[a-z_][a-z0-9_]*)")


def modules() -> dict:
    """{module path: its source file} of car-adv (lib.rs is the crate itself)."""
    found = {}
    for path in sorted(CRATE.rglob("*.rs")):
        parts = list(path.relative_to(CRATE).with_suffix("").parts)
        if parts[-1] == "mod":
            parts = parts[:-1]
        if parts == ["lib"]:
            continue
        found["::".join(parts)] = path
    return found


def code(path: Path) -> str:
    """The file's code: comments out, its `#[cfg(test)] mod` (the file's last item) out."""
    lines = path.read_text(encoding="utf-8").splitlines()
    for index, line in enumerate(lines):
        if line.strip() == "#[cfg(test)]":
            following = next((each.strip() for each in lines[index + 1:] if each.strip()), "")
            if following.startswith(("mod ", "pub mod ", "pub(crate) mod ")):
                lines = lines[:index]
                break
    return "\n".join(line.split("//", 1)[0] for line in lines)


def python_item(module: str):
    dotted = module.replace("::", ".")
    while dotted:
        item = STACK.ITEM.get(STACK._q(dotted))
        if item is not None:
            return item
        dotted = dotted.rpartition(".")[0]
    return None


def item_of(module: str):
    return PLACED.get(module) or python_item(module)


def _resolve(path: str, known: set):
    while path and path not in known:
        path = path.rpartition("::")[0]
    return path or None


def edges() -> dict:
    """{(from item, to item): the module pairs that make it} over every `crate::` and `super::` path."""
    found_modules = modules()
    known = set(found_modules)
    found = defaultdict(set)
    for module, path in found_modules.items():
        text = code(path)
        targets = {_resolve(each, known) for each in CRATE_PATH.findall(text)}
        own = module.split("::") if path.name == "mod.rs" else module.split("::")[:-1]
        for supers, rest in SUPER_PATH.findall(text):
            up = supers.count("super::") - 1
            base = own[:len(own) - up] if up <= len(own) else []
            targets.add(_resolve("::".join(base + [rest]), known))
        here = item_of(module)
        for target in targets - {None}:
            there = item_of(target)
            if there != here:
                found[(here, there)].add(module + " -> " + target)
    return found


class PlacementTests(unittest.TestCase):
    def test_every_module_is_on_one_item(self):
        unplaced = sorted(module for module in modules() if item_of(module) not in STACK.ITEMS)
        self.assertEqual(unplaced, [], "place each in PLACED (or give it a Python twin's path)")

    def test_placed_names_only_modules_the_python_placement_cannot_give(self):
        known = set(modules())
        self.assertEqual(sorted(set(PLACED) - known), [], "PLACED names a module car-adv no longer has")
        self.assertEqual(sorted(module for module in PLACED if python_item(module) is not None), [],
                         "the Python placement gives these: take them out of PLACED")

    def test_a_module_with_a_python_twin_sits_where_the_twin_does(self):
        for module in modules():
            twin = STACK.ITEM.get(STACK._q(module.replace("::", ".")))
            if twin is not None:
                with self.subTest(module=module):
                    self.assertEqual(item_of(module), twin)

    def test_every_rust_edge_is_the_python_graphs_or_a_listed_port_edge(self):
        found = edges()
        new = {edge: sorted(made)[:4] for edge, made in found.items()
               if edge not in STACK.EDGES and edge not in PORT_EDGES}
        self.assertEqual(new, {}, "an edge the Python graph does not have: list it in PORT_EDGES with what makes it")

    def test_each_port_edge_is_still_one_and_not_the_python_graphs(self):
        found = edges()
        for edge in PORT_EDGES:
            with self.subTest(edge=edge):
                self.assertIn(edge, found, "no longer an edge: take it out")
                self.assertNotIn(edge, STACK.EDGES, "the Python graph has it: take it out")


if __name__ == "__main__":
    unittest.main()
