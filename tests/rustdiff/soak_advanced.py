"""The soak's advanced edition (soak.py --edition advanced, seat advsoak): how its world is laid out, what is armed in it
and how, and the proof that the watcher really loaded it.

The advanced watcher is another program than the standard one: its core is the advanced workspace's `car_core.dll`
(advanced/rust car-adv-host) beside the same C# host, it keeps a second database open (config/advanced/advanced.sqlite) and
its capabilities hold state of their own. So:

* the layout is the archive's. Rust: `app\\bin` holds the host, the advanced core, the advanced console core (the bridge's
  program) and `app\\src`, `app\\.codex-plugin` what build/rust_release.py's own `collect_app` and `declare` put in an advanced
  archive - the advanced package's catalogs and the stub `__init__.py` by which the core knows its edition. Python: v0.6.26's
  `codex_auto_resume` and `codex_auto_resume_advanced` side by side in one `app\\src`, as build/make_release.py lays them, taken out
  of git (the bundled interpreter, as the standard reference);
* the capabilities of ARMED are turned on as a person turns them on in the Dashboard: `advanced-list`, then one `advanced-arm`
  each with the revision, the generation, the Codex version and the warnings the list showed, through the bridge of the engine
  under test (v0.6.26's `controlcli serve`, the Rust `bridge serve`), while the watcher runs. The same list, the same order, the
  same choices in both engines;
* the proof (`proof_missing`): the installation's own status says `advanced`, every capability of ARMED reads on, and the
  watcher itself - no bridge asks a capability at a tick - wrote what armed capabilities did at its tick into
  advanced.sqlite. Without all three in PROOF_SECONDS the run ends there, loudly (`NotAdvanced`); a standard core under
  `--edition advanced` never gets past it. At the end the same list is read again: a capability that turned itself off on
  the way fails the run, for its memory would have been the standard edition's.

The guards: what soak.py sets for every run, and CAR_NO_REAL_SECRETS, CAR_NO_REAL_NETWORK, CAR_NO_REAL_IPC and CAR_NO_REAL_TOAST
(GUARDS), each naming a file of the scratch tree where it can, so a refused attempt is counted in the report (`refused`: none is
expected). CAR_NO_REAL_PROCESSES stays unset, as in the standard run: with it the watcher reads a stand-in list instead of
this PC's processes and never sees the scratch tree's own ChatGPT.exe and codex.exe, so every recovery waits for the app
(tests/rustdiff/README.md). v0.6.26's Python reads none of these variables: what keeps it from anything real is the scratch
profile and that nothing of LEFT_OUT is armed.
"""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import queue
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import threading
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
EDITION = "advanced"
PACKAGE = "codex_auto_resume_advanced"
CORE_DIR = ROOT / "advanced" / "rust" / "target" / "release"
# How long the watcher has, from its start, to show that the advanced edition is loaded and at work.
PROOF_SECONDS = 180.0

# What is turned on, in this order, and what each does on the scratch world. `choices`: what its card sets once it is on.
ARMED = (
    ("goal_continuation", "asked for every usage-limit recovery (P3, P5, P16): reads Codex's goals"),
    ("queue_for_open", "asked for a usage limit of a conversation the app does not hold (P16)"),
    ("other_sessions", "asked which kinds of conversation are watched, every tick (P18)"),
    ("marker_free_continuation", "the channel of each send while its ceilings have a unit (P5, P15): thread/queue/add"),
    ("capacity_retry", "takes up and paces each serverOverloaded failure (P17, P3)"),
    ("early_reset", "one usage probe every five minutes while a usage limit waits (P7, P3)"),
    ("once_more_when_unsure", "asked for a continuation that cannot be proven (P7); resends none here"),
    ("send_now", "reads a person's requests, every tick (P7); none is made here"),
    ("parallel_dispatch", "sends of one tick wait for their receipts on workers (P12)"),
    ("empty_response", "once a minute looks at every turn completed in the last hour, twice (P8, P2)"),
    ("subagent_parent", "once a minute looks for subagents that stopped (P8, P2, P4)"),
    ("usage_meter", "reads usage through one app server every five minutes and keeps the windows (P8)"),
    ("usage_analytics", "every ten minutes reads what the rollouts added, and each meter reading (P8)"),
    ("every_conversation", "widens which conversations are detected, every tick (P19)"),
    ("fleet_view", "every five minutes writes this PC's status on a thread of its own (P8)"),
    ("structured_rules", "asked for each failure, reads a person's rules (P17, P3); none is set here"),
    ("codex_gave_up", "asked for each failure (P17, P3); takes up none of the script's"),
    ("compact_continue", "asked for each failure and every tick (P17, P8); no conversation here runs out of context"),
    ("keep_going", "reads its picked conversations every tick (P8); none is picked here"),
    ("reset_message", "reads its messages every tick (P8); none is written here"),
    ("prompt_queue", "asked for each send, reads its prompts every tick (P2, P5, P15); none is queued here"),
)
# The bridge's `advanced-option` requests once everything is on: capability, choice, value.
CHOICES = (("usage_meter", "poll_minutes", 5),)

# Every other capability of the two registries, and why it stays off.
LEFT_OUT = {
    # A network.
    "compat_report": "network: sends a compatibility report; asks nothing at a tick",
    "idle_update_check": "network: reads the release list",
    "push_notices": "network, secrets: ntfy, a webhook, Telegram or email",
    "telegram_remote": "network, secrets, a launched resident",
    "telegram_continue": "network, secrets: Telegram's answers",
    # An account or its secrets.
    "status_feed": "network: a launched courier reads OpenAI's status page",
    "account_switch": "an account's sign-in file",
    "account_auto_switch": "accounts' sign-in files",
    "window_anchor": "an account: starts the five-hour window with a turn of its own",
    "reset_credit": "spends a reset credit",
    # Power.
    "power_after_tasks": "power: shuts down or sleeps",
    "wake_for_reset": "power: sets this PC's wake timer, for which v0.6.26 has no guard",
    # A launched program, or a listening one.
    "start_with_codex": "a launched program: starts the watcher through WMI and Codex's start",
    "crash_restart": "a launched program: a supervisor beside the watcher",
    "local_api": "a launched resident that listens on a port",
    "local_api_actions": "local_api's",
    "local_api_lan": "local_api's",
    # A real Codex, or a second chat client.
    "codex_chat": "a person's chat: a second chat client",
    "steer_send": "a turn the real app runs, through its machine-wide pipe",
    "usage_pause": "stops a turn the real app runs, through its machine-wide pipe, for which v0.6.26 has no guard",
    "open_to_send": "opens conversations in the real app",
    "headless_run": "runs the turn on an engine of its own, where app_cycle's answer is to wait for the app",
    "model_fallback": "runs the turn on an engine of its own with another model",
    # Nothing at a tick, at a recovery or for a conversation: a button a person presses.
    "open_codex_button": "an action: nothing to ask at a tick",
    "long_reset_message": "an action: nothing to ask at a tick",
    # It would change what an event of the script is answered with.
    "usage_wrap_up": "sends a message of its own into a conversation when a reading passes 90%, which the script counts as a "
                     "second continuation",
    "unknown_failure_budget": "sends for other_error, whose answer in the script is silence",
    "sign_in_retry": "sends for unauthorized, whose answer in the script is silence",
    "silent_continuation": "the other of the two ways to send without a marker: of both, each send has one",
    # Not offered (the registry holds them back), so there is nothing to turn on.
    "codex_retry_settings": "not offered by this version",
    "stop_hook_continuation": "not offered by this version",
    "python_choice": "offered only beside a runtime folder: which Python runs the product",
}


class NotAdvanced(RuntimeError):
    """The watcher under test is not the advanced edition at work: the run ends at its start."""


def armed_ids() -> tuple:
    return tuple(capability for capability, _ in ARMED)


# ------------------------------------------------------------------------------------------------ the layouts


def reference_tree(tag: str, folder: Path) -> Path:
    """`tag`'s advanced edition as its archive lays it out, taken out of git into `folder`: `app\\src` with core and the
    advanced package beside it, the manifest in `app\\.codex-plugin`. Answers that `src`."""
    archive = subprocess.run(["git", "-C", str(ROOT), "archive", "--format=tar", tag, "src/codex_auto_resume",
                              "advanced/src/" + PACKAGE, ".codex-plugin/plugin.json"], capture_output=True,
                             creationflags=NO_WINDOW)
    if archive.returncode != 0:
        raise SystemExit("%s's advanced edition is not in this checkout: %s" % (
            tag, archive.stderr.decode("utf-8", "replace").strip()[:200]))
    app = folder / "app"
    out = folder / "tag"
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
        tar.extractall(out, filter="data")
    (app / "src").mkdir(parents=True)
    shutil.move(str(out / "src" / "codex_auto_resume"), str(app / "src" / "codex_auto_resume"))
    shutil.move(str(out / "advanced" / "src" / PACKAGE), str(app / "src" / PACKAGE))
    shutil.move(str(out / ".codex-plugin"), str(app / ".codex-plugin"))
    shutil.rmtree(out)
    return app / "src"


def core_files() -> tuple:
    """What the advanced workspace builds for `app\\bin` that this run starts: the core the host loads, and the console
    core, whose `bridge` role the arming goes through."""
    return "car_core.dll", "codex-auto-resume.exe"


def install_package(home: Path, core_dir: Path, work: Path) -> None:
    """The advanced archive's `app` under `home`, but its windows and launchers: build/rust_release.py's own `collect_app` and
    `declare` (the data, the stub `__init__.py` that says the edition, the manifest), and the advanced workspace's binaries."""
    if str(ROOT / "build") not in sys.path:
        sys.path.insert(0, str(ROOT / "build"))
    import rust_release
    stage = work / "stage"
    release = rust_release.version()
    rust_release.collect_app(stage, EDITION, release)
    rust_release.declare(stage, EDITION, release)
    shutil.copytree(stage / "payload" / "app", home / "app", dirs_exist_ok=True)
    shutil.rmtree(stage)
    target = home / "app" / "bin"
    target.mkdir(parents=True, exist_ok=True)
    for name in core_files():
        shutil.copyfile(core_dir / name, target / name)


def words_of(text: str) -> str:
    """A continuation without the blank line and the marker it may end with."""
    words, found, _ = text.rpartition("\n\n[codex-auto-resume:")
    return words if found else text


def guards(driver: Path) -> dict:
    """The guards only this edition's run sets, each naming the file a refused attempt is written to (GUARDS of the module's
    header)."""
    return {"CAR_NO_REAL_SECRETS": str(driver / "refused-secrets.txt"),
            "CAR_NO_REAL_NETWORK": str(driver / "refused-network.txt"),
            "CAR_NO_REAL_TOAST": str(driver / "refused-toast.txt"), "CAR_NO_REAL_IPC": "1"}


def refused(driver: Path) -> dict:
    """{guard: attempts refused} of the run: how many lines each guard's file holds (no text of them)."""
    found = {}
    for kind in ("secrets", "network", "toast"):
        try:
            found[kind] = len((driver / ("refused-%s.txt" % kind)).read_text(encoding="utf-8", errors="replace").splitlines())
        except OSError:
            found[kind] = 0
    return found


# ------------------------------------------------------------------------------------------------ the bridge


class Bridge:
    """The long-lived bridge of the engine under test, as the Dashboard holds it: one request a line, one reply a line."""

    def __init__(self, command: list, environment: dict, cwd: Path, seconds: float = 120.0):
        self.seconds, self.number, self.lines = seconds, 0, queue.Queue()
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                        env=environment, cwd=str(cwd), creationflags=NO_WINDOW, encoding="utf-8")
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        for line in self.process.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def ask(self, name: str, argument=None) -> dict:
        """The reply of one request; NotAdvanced where there is none."""
        self.number += 1
        try:
            self.process.stdin.write(json.dumps({"id": self.number, "command": name, "argument": argument}) + "\n")
            self.process.stdin.flush()
            line = self.lines.get(timeout=self.seconds)
        except (OSError, queue.Empty):
            line = None
        if line is None:
            raise NotAdvanced("the bridge did not answer %s" % name)
        return json.loads(line)["reply"]

    def __enter__(self):
        return self

    def __exit__(self, *_):
        try:
            self.process.stdin.close()
            self.process.wait(timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            self.process.kill()
            self.process.wait()


def result(reply: dict, what: str) -> dict:
    if not isinstance(reply, dict) or not reply.get("ok") or not isinstance(reply.get("result"), dict):
        raise NotAdvanced("%s was refused: %s" % (what, (reply or {}).get("error_code")))
    return reply["result"]


def listing(bridge) -> dict:
    """`advanced-list`: a standard installation's bridge knows no such command and refuses it."""
    return result(bridge.ask("advanced-list", {}), "advanced-list")


def arm(bridge, fleet_folder: Path, pause=time.sleep, clock=time.monotonic, seconds: float = PROOF_SECONDS) -> dict:
    """Turns ARMED on as the Dashboard does, then CHOICES and the fleet's folder; the last listing. NotAdvanced where
    anything is refused."""
    until = clock() + seconds
    while True:
        # A person arms what the page shows once the watcher has written which Codex is here.
        shown = listing(bridge)
        if shown.get("engine_version") is not None:
            break
        if clock() >= until:
            raise NotAdvanced("the watcher named no Codex version to arm for in %d s" % seconds)
        pause(1.0)
    for capability in armed_ids():
        shown = listing(bridge)
        card = {each["id"]: each for each in shown["capabilities"]}.get(capability)
        if card is None:
            raise NotAdvanced("this edition offers no %s" % capability)
        answer = result(bridge.ask("advanced-arm", {
            "capability": capability, "state": "armed", "revision": card["revision"], "generation": shown["generation"],
            "engine_version": shown["engine_version"], "warnings": card["warnings"], "keep_on": False}),
            "turning on " + capability)
        if answer.get("done") is not True:
            raise NotAdvanced("%s was not turned on: %s" % (capability, answer.get("refusal")))
    for capability, key, value in CHOICES:
        answer = result(bridge.ask("advanced-option", {"capability": capability, "key": key, "value": value,
                                                       "generation": listing(bridge)["generation"]}), "the choice " + key)
        if answer.get("done") is False:
            raise NotAdvanced("%s's %s was not set" % (capability, key))
    if "fleet_view" in armed_ids():
        fleet_folder.mkdir(parents=True, exist_ok=True)
        answer = result(bridge.ask("advanced-fleet-save", {"alias": "soak", "folder": str(fleet_folder),
                                                           "generation": listing(bridge)["generation"]}), "the fleet's folder")
        if answer.get("done") is False:
            raise NotAdvanced("the fleet's folder was not taken: %s" % answer.get("problem"))
    return listing(bridge)


def standing(shown: dict) -> dict:
    """{capability: where it stands now} of ARMED, from a listing."""
    cards = {each["id"]: each for each in shown.get("capabilities") or ()}
    return {capability: cards.get(capability, {}).get("state", "absent") for capability in armed_ids()}


# ------------------------------------------------------------------------------------------------ the proof


def database(home: Path) -> Path:
    return home / "config" / "advanced" / "advanced.sqlite"


def activity(home: Path, since: float = 0.0) -> dict:
    """{capability: [lines the watcher journalled of it, the last one's time]}: what advanced.sqlite says each capability did
    (`acted` and its own words) since `since`, read-only. Empty where there is no such file."""
    path = database(home)
    if not path.is_file():
        return {}
    try:
        connection = sqlite3.connect("file:%s?mode=ro" % path.as_posix(), uri=True, timeout=20)
    except sqlite3.Error:
        return {}
    try:
        return {row[0]: [row[1], row[2]] for row in connection.execute(
            "SELECT capability, count(*), max(at) FROM journal WHERE capability IS NOT NULL AND at >= ? AND "
            "code NOT IN ('armed', 'watched', 'disarmed', 'all_off', 'tripped', 'reset') GROUP BY capability", (since,))}
    except sqlite3.Error:
        return {}
    finally:
        connection.close()


def acted_at_tick(home: Path) -> list:
    """The capabilities advanced.sqlite says answered at the watcher's tick: only a watcher with the plug asks one there."""
    path = database(home)
    if not path.is_file():
        return []
    try:
        connection = sqlite3.connect("file:%s?mode=ro" % path.as_posix(), uri=True, timeout=20)
    except sqlite3.Error:
        return []
    try:
        return sorted({row[0] for row in connection.execute(
            "SELECT capability FROM journal WHERE code = 'acted' AND point = 'tick'") if row[0]})
    except sqlite3.Error:
        return []
    finally:
        connection.close()


def proof_missing(edition, states: dict, acted: list):
    """What is still missing of the proof that this is the advanced edition at work, or None. Pure."""
    if edition != EDITION:
        return "the installation says its edition is %s" % edition
    off = sorted(capability for capability in armed_ids() if states.get(capability) != "armed")
    if off:
        return "not on: %s" % ", ".join(off)
    if not set(acted) & set(armed_ids()):
        return "the watcher wrote no armed capability's tick into advanced.sqlite"
    return None


def turned_off(home: Path) -> dict:
    """{capability: why} of ARMED that its own row in advanced.sqlite no longer holds on, read-only; empty where the file
    cannot be read now (the next look asks again)."""
    path = database(home)
    try:
        connection = sqlite3.connect("file:%s?mode=ro" % path.as_posix(), uri=True, timeout=20)
    except sqlite3.Error:
        return {}
    try:
        rows = {row[0]: (row[1], row[2]) for row in connection.execute("SELECT capability, state, reason FROM arming")}
    except sqlite3.Error:
        return {}
    finally:
        connection.close()
    return {capability: rows.get(capability, ("absent", None))[1] or "off" for capability in armed_ids()
            if rows.get(capability, ("absent", None))[0] != "armed"}


# ------------------------------------------------------------------------------------------------ the pair


# What a run prints once its proof is in; a pair's Rust run waits for its reference's.
PROVEN = "the advanced edition is loaded and at work"


def wait_for_reference(pair, log: Path, pause=time.sleep, clock=time.monotonic, seconds: float = 2 * PROOF_SECONDS) -> None:
    """Returns once the reference run of a pair says PROVEN in its log; NotAdvanced where it ended, or never says it - at the
    start, not after the hours."""
    until = clock() + seconds
    while True:
        try:
            text = log.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        if PROVEN in text:
            return
        if pair.poll() is not None or clock() >= until:
            said = next((line for line in reversed(text.splitlines()) if line.strip()), "nothing")
            raise NotAdvanced("the v0.6.26 reference did not show its advanced edition; it said: %s" % said[:300])
        pause(1.0)


def stop_reference(pair, stop_file: Path, seconds: float = 180.0) -> None:
    """Ends the reference run of a pair by its own way out, so that it ends what it started; by pid where it does not."""
    stop_file.write_text("stop", encoding="ascii")
    try:
        pair.wait(timeout=seconds)
    except subprocess.TimeoutExpired:
        pair.terminate()
        pair.wait()
    stop_file.unlink(missing_ok=True)


def text_lines(found: dict) -> list:
    """The report's lines of an advanced run."""
    lines = ["armed (%d): %s" % (len(found["armed"]), ", ".join(found["armed"])),
             "proof at the start: edition %s; the watcher's own tick wrote %s" % (
                 found["proof"]["edition"], ", ".join(found["proof"]["acted_at_tick"]))]
    if found.get("held") is None:
        lines.append("armed at the end: not read (the watcher had ended)")
    else:
        lines.append("armed at the end: %s" % ("all" if found["held"] else "NOT ALL, off: %s" % json.dumps(found["turned_off"])))
        lines.append("journal lines by capability: %s" % json.dumps({name: each[0] for name, each in found["activity"].items()}))
        lines.append("sent through thread/queue/add: %d; refused by a guard: %s" % (found["queue_adds"],
                                                                                   json.dumps(found["refused"])))
    return lines
