"""CODEX_AR_CORE=rust: the `Engine` the frozen scenario modules build, as car-engine (S4.2, PLAN 4.2 and 4.3).

`shim.install()` puts this class in place of `codex_auto_resume.engine.Engine` as the package loads, so every module that
builds an engine - a test's harness, the watcher's App, Rescan, the Diagnostics check - builds this one. Each engine is
a session of one `car-harness serve` process the whole run shares (rust/crates/car-harness/src/proxy.rs), holding one
car-engine `Engine`; every method call goes there, and everything the engine asks of its world comes back over the same pipe and is answered here
by the objects the test handed in, unchanged: its store, its source, its backend, its clock, its log, its notifier,
its words for this time, jitter's draw (`_random`), `time.localtime` and the environment. So a scenario is the same
test, unedited, deciding on the Rust engine, with every row it reads written by the test's own store.

What the modules read and set of an engine besides its methods (listed from the modules and the product code they
drive - tests/test_*.py and checkup/rescan/runtime): `store`, `source`, `backend`, `clock`, `log`, `notify`, `plug`,
`home_lock`, `engine_state`, `connectivity`, `once_words`, `retiring`, `home_key`, `language`, `options` (a dict the
test may write into), `policy_values` and `managed` (what `apply_policy` adopted), `detection_failed`, `handed_waits`,
`_usage_cache` (set to None: the next look reads usage again) and `_random` (the draw jitter asks). The attributes
are this object's own; `options`, `retiring`, `once_words`, `home_key` and `managed` (seat proxy5a3: a test may set it
on the engine) are handed to car-engine before each call, and what car-engine holds of them is read back after it.

Not a test module (no `test_` prefix), and stdlib only at import: the product's modules are imported where used.
"""
from __future__ import annotations

from contextlib import nullcontext
import enum
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import weakref

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_POPEN = subprocess.Popen


def _lane_popen():
    """The lane's own process start (seat corefix): the shim's, taken before any test ran, so a test that patches
    subprocess.Popen to refuse or count the product's starts (wiregolden's ProcessRefused) never meets this harness's."""
    taken = getattr(sys.modules.get("rustdiff_shim"), "lane_popen", None)
    return (taken() if callable(taken) else None) or _POPEN


ROOT = Path(__file__).resolve().parents[2]
_DEFAULT = object()
# car-platform realworld.rs's guards, as tests/rustdiff/shim.py's REAL_WORLD names them (seat coreharness; this file loads
# by path, alone): set, the server refuses a power action and a launch of ours, keeping no record.
REAL_WORLD = {"CAR_NO_REAL_POWER": "1", "CAR_NO_REAL_LAUNCH": "1", "CAR_NO_REAL_SECRETS": "1", "CAR_NO_REAL_NETWORK": "1"}


def harness() -> Path:
    named = os.environ.get("CODEX_AR_HARNESS_EXE")
    if named:
        return Path(named)
    target = Path(os.environ["CARGO_TARGET_DIR"]) if os.environ.get("CARGO_TARGET_DIR") else ROOT / "rust" / "target"
    return target / "release" / "car-harness.exe"


def plain(value):
    """A Python value as JSON carries it to car-engine."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, dict):
        return {str(key): plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return sorted((plain(item) for item in value), key=repr)
    if hasattr(value, "value") and isinstance(getattr(value, "value"), (str, int)):     # an Enum
        return value.value
    if hasattr(value, "__dataclass_fields__"):
        return {name: plain(getattr(value, name)) for name in value.__dataclass_fields__}
    if isinstance(value, Path):
        return str(value)
    return repr(value)


def _gates(vector):
    return {name: tuple(gate) if isinstance(gate, list) else gate for name, gate in (vector or {}).items()}


class _Pipe:
    """The one `car-harness serve` of this process, started at the first engine; its sessions are the engines.

    One lock, re-entered by the thread that holds it: an answer may call another engine (a backend that ticks a second
    engine while the first one's send waits), whose request then goes out nested and is answered before the first
    one's answer is written. An engine let go is closed at the next request, never from the collector's thread."""

    def __init__(self):
        self.lock, self.process, self.next_session, self.next_id, self.depth = threading.RLock(), None, 0, 0, 0
        self.gone = []
        # seat proxy5h2: P12's workers write beside the tick (one line at a time), each engine by its session
        self.write_lock, self.engines, self.workers = threading.Lock(), weakref.WeakValueDictionary(), {}

    def start(self):
        if self.process is None or self.process.poll() is not None:
            # car-platform realworld.rs's guards (seat coreharness): no power action, no window of ours started.
            environment = dict(os.environ, **REAL_WORLD)
            self.process = _lane_popen()([str(harness()), "serve"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                            stderr=subprocess.DEVNULL, creationflags=NO_WINDOW, cwd=str(ROOT),
                                            env=environment)
        return self.process

    def session(self) -> int:
        with self.lock:
            self.next_session += 1
            return self.next_session

    def write(self, message):
        process = self.start()
        with self.write_lock:
            process.stdin.write((json.dumps(message, ensure_ascii=True) + "\n").encode("utf-8"))
            process.stdin.flush()

    def read(self):
        line = self.process.stdout.readline()
        if not line:
            raise _Exited("car-harness ended (exit %s)" % self.process.poll())
        return json.loads(line)

    def let_go(self, session):
        self.gone.append(session)

    def request(self, engine, call, **fields):
        with self.lock:
            self.depth += 1
            try:
                if self.depth == 1 and self.gone:
                    closing, self.gone[:] = list(self.gone), []
                    self.next_id += 1
                    self.write({"id": self.next_id, "call": "proxy.close", "session": 0, "sessions": closing})
                    self.read()
                self.next_id += 1
                self.write(dict(fields, id=self.next_id, call=call, session=engine._session))
                return engine._pump()["reply"].get("value")
            finally:
                self.depth -= 1


PIPE = _Pipe()


def _workers():
    """engineworkers.py (seat proxy5h2), loaded by path once, as shim.py loads this module."""
    found = sys.modules.get("rustdiff_engineworkers")
    if found is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location("rustdiff_engineworkers",
                                                      Path(__file__).resolve().with_name("engineworkers.py"))
        found = importlib.util.module_from_spec(spec)
        sys.modules["rustdiff_engineworkers"] = found
        spec.loader.exec_module(found)
    return found


class _Exited(RuntimeError):
    """car-harness ended while an engine call was waiting for it."""


class Panic(Exception):
    """Raised by a seam object the test hands in (a store, source or backend method): car-harness panics at that call
    instead of handing car-engine an exception - what a panic in a Rust seam would be. The reference meets the same
    call raising, which is what it catches; a diff holds the two to the same outcome."""


class _HarnessView:
    """The view car-engine handed a plug's hook (P2, P8, P22), read from the Python side: each read is car-engine's own
    view's, by a callback while car-harness waits (the innermost view it holds - at an errand's run, that run's).

    Seat coreharness: a plug may keep the view it was shown and read it after the tick (the reference's StoreView is an
    object whose reads are the store's, looked up when used). car-engine's view lives only as long as the hook, so once
    the engine call that made this one has returned, `now` is the moment it was made (read of car-engine's view then)
    and each read is the reference's StoreView over the same store, moment, engine's last usage and home: the test's
    own store read at use time, as the reference's kept view reads it."""

    def __init__(self, engine):
        object.__setattr__(self, "_engine", engine)
        object.__setattr__(self, "_after", None)
        object.__setattr__(self, "_now", engine._callback(["view", "now", []]))

    def let_go(self):
        """The engine call returned: from here on the reads are the kept view's."""
        from codex_auto_resume.engine.storeview import StoreView
        engine = self._engine
        object.__setattr__(self, "_after", StoreView(engine.store, self._now, engine.last_usage,
                                                     home_key=engine.home_key))

    @property
    def now(self):
        return self._now

    def __getattr__(self, name):
        from codex_auto_resume.engine.storeview import VIEW_READS
        if name not in VIEW_READS:
            raise AttributeError(name)
        after = self.__dict__.get("_after") if "_after" in self.__dict__ else object.__getattribute__(self, "_after")
        if after is not None:
            return getattr(after, name)

        def read(*arguments, **keywords):
            found = self._engine._callback(["view", name, plain(list(arguments))])
            if name == "last_usage" and isinstance(found, list):
                # the engine's last_usage() as the reference's view hands it: (when, the windows) (seat coreharness)
                return (found[0], found[1])
            return found
        return read


class _HarnessGuard:
    """One of core's errand guards, as an errand enters it: `permitted` read by car-engine under the store's lock, the
    guard held while the block runs (car-harness proxyplug.rs `guard_entered`). One guard is one call of car-engine's
    guards, which enters once; so a second `with` of the same guard is refused - False, nothing asked - as the
    reference's `_Once` refuses it (domain/plughands.py; seat coreharness)."""

    def __init__(self, engine):
        self._engine, self._used, self._held = engine, False, False

    # plughands._Once, the shape a Python errand is handed: entered once, and False - no guard, no transaction - when
    # entered again. car-engine's guards are a closure that enters and leaves one guard per call, so one asked for and
    # entered twice is one call (seat covcases); how many an errand asks for is car-engine's count.
    def __enter__(self):
        if self._used:
            return False
        self._used = True
        permitted = self._engine._callback(["guard_enter"])
        self._held = True
        return permitted

    def __exit__(self, *unused):
        if self._held:
            self._held = False
            self._engine._callback(["guard_exit"])
        return False


# What car-engine reads of `engine.managed` (car-harness proxy.rs `managed`): each Managed field the engine holds,
# synced on every call - a test that sets `h.engine.managed = SimpleNamespace(disable_auto_resume=True)` holds the
# reference's engine back where it reads that attribute (seat proxy5a3).
MANAGED_FIELDS = ("disable_auto_resume", "force_observe_only", "disable_update_check", "disable_status_file",
                  "max_recovery_attempts", "quiet_hours", "disable_power_action")


def _managed_fields(managed):
    """`engine.managed` as car-harness reads it (proxy.rs `managed`): the fields of managed.Managed, read off whatever
    the test assigned, each missing one at its default (seat coreharness; Integration 16 keeps proxy5a3's name)."""
    from codex_auto_resume import managed as admin
    return {name: plain(getattr(managed, name, getattr(admin.NONE, name)))
            for name in admin.Managed.__dataclass_fields__}


class _ReferenceNames(type):
    """A name the proxy class does not have, read of the class itself (`Engine._plugged_text`), is the reference
    class's (seat corefix): as the shim leaves a module's other names the reference's, so that a test reading them reads
    Python's (shim.py), a test that reads the source of one of the reference engine's methods reads it. Never an
    instance's attribute: what an engine holds and does is car-engine's (an instance's lookup does not come here)."""

    def __getattr__(cls, name):
        reference = cls.__dict__.get("__wrapped__")
        if reference is None or name.startswith("__"):
            raise AttributeError(name)
        return getattr(reference, name)


class Engine(metaclass=_ReferenceNames):
    """car-engine's `Engine`, with the reference's constructor."""

    def __init__(self, *arguments, **keywords):
        # Built as the reference's Engine is, through engine/options.py's OptionsMixin.__init__ (seat corefix), which
        # install() makes this proxy's own `_open`: the harnesses that record a scenario's calls and hand it a plug
        # (tests/neutral.py, tests/callrecord.py) patch that one function, and see this engine built as they see
        # the reference's.
        from codex_auto_resume.engine import options as reference_options
        built = reference_options.OptionsMixin.__init__
        if getattr(built, "__module__", None) == reference_options.__name__ and not getattr(built, "rust_core", None):
            # Integration 16 (step 3e): install() has not run - a diff that builds the reference's Engine and this one in
            # one process (diffs_engine_panics, diffs_engine_pool) - so the reference's own OptionsMixin.__init__ is
            # still in place, and run on this object it would set the proxy's fields (`_usage_cache` calls car-harness)
            # before `_open` made the session (corefix's form read `_session` there and raised). The proxy's own
            # constructor runs instead; a harness's patch of that function (not the reference's own) still sees it.
            self._open(*arguments, **keywords)
            return
        built(self, *arguments, **keywords)

    def _open(self, store, source, backend, *, dispatch_lock=nullcontext, clock=time.time, log=None,
              options=None, notify=None, language=None, home_lock=None, engine_state=None, plug=None,
              connectivity=None, home_key="", open_store=None, once_words=None):
        import random
        from codex_auto_resume.domain.plug import guard
        from codex_auto_resume import managed as admin, settings as policy
        set_ = object.__setattr__
        set_(self, "_guards", [])
        set_(self, "_raised", {})
        set_(self, "_usage_cached", False)
        # Seat coreharness (round 3): car-engine's own fields a test reads, mirrored after every call (`_mirror`).
        set_(self, "_usage_held", None)
        set_(self, "_loaded_cache", {})
        set_(self, "_early_at", None)
        set_(self, "_more_quiet", ())
        set_(self, "_early_look", None)
        set_(self, "_seen_queued_cleared_at", float("-inf"))
        self.store, self.source, self.backend = store, source, backend
        self.plug = guard(plug)
        self.dispatch_lock, self.clock = dispatch_lock, clock
        self.home_key, self.retiring = home_key, False
        self.open_store = open_store
        self.once_words = once_words
        self.log = log or (lambda *args: None)
        self.notify = notify or (lambda *args: None)
        self.language = language or "en"
        self.policy_values = policy.defaults()
        self.managed = admin.NONE
        self.home_lock = home_lock or (lambda: True)
        self.engine_state = engine_state or (lambda: "verified")
        self.connectivity = connectivity or (lambda: None)
        self._random = random.Random()
        self.detection_failed, self.handed_waits = None, {}
        set_(self, "options", {})
        set_(self, "_session", PIPE.session())
        PIPE.engines[self._session] = self
        weakref.finalize(self, PIPE.let_go, self._session)
        given = dict(options or {})
        set_(self, "_plug_objects", {})
        handed = None if self.plug.null else {"edition": str(getattr(self.plug.edition, "value", self.plug.edition)),
                                              "badge": str(self.plug.badge)}
        reply = self._request("proxy.open", options=plain(given), home_key=home_key, language=language,
                              once_words=once_words is not None, plug=handed, open_store=open_store is not None)
        self._raise_if(reply)
        # car-engine's own defaults with what was given applied, as it holds them; a name it does not know is kept as
        # given (the reference's dict keeps every name).
        self._take_options(given)
        self._mirror(reply.get("state") if isinstance(reply, dict) else None)

    # ------------------------------------------------------------------ the pipe
    def _pump(self):
        """Read car-harness until a reply or a callback's answer, answering every question it asks meanwhile."""
        while True:
            message = PIPE.read()
            if "worker" in message:
                # seat proxy5h2: a P12 worker's ask, answered on that worker's own thread (engineworkers.py)
                _workers().route(sys.modules[__name__], PIPE, message)
                continue
            if "ask" in message:
                PIPE.write(self._answer(message["ask"], message.get("args") or []))
                continue
            return message

    def _request(self, call, **fields):
        return PIPE.request(self, call, **fields)

    def _callback(self, args):
        PIPE.write({"callback": plain(args)})
        message = self._pump()
        if "raise" in message:
            raise self._exception(message["raise"])
        return message.get("value")

    def _exception(self, name):
        known = self._raised.get(name)
        if known is not None:
            return known
        if name == "StoreError":
            from codex_auto_resume.store import StoreError
            return StoreError("car-engine: StoreError")
        found = getattr(__builtins__ if isinstance(__builtins__, dict) is False else None, name, None) \
            if not isinstance(__builtins__, dict) else __builtins__.get(name)
        if isinstance(found, type) and issubclass(found, BaseException):
            return found("car-engine: %s" % name)
        return RuntimeError("car-engine: %s" % name)

    def _raise_if(self, reply):
        if isinstance(reply, dict) and "raised" in reply:
            raise self._exception(reply["raised"])

    def _sync(self):
        return {"options": plain(self.options), "retiring": bool(self.retiring), "once_words": self.once_words is not None,
                "home_key": self.home_key, "managed": self._managed_fields(),
                "record_problem": self._record_problem_replaced(), "open_store": self.open_store is not None,
                # seat coreharness: the adopted policy a test assigns and `engine._loaded_cache` as it holds it
                "policy_values": plain(self.policy_values),
                "loaded_cache": {str(thread): plain(list(pair)) for thread, pair in self._loaded_cache.items()}}

    def _managed_fields(self):
        """`engine.managed` field by field (seat coreharness's method; test_rust_proxy_harness ManagedTests)."""
        return _managed_fields(self.managed)

    # seat proxy5f2: the reference's private `_record_problem(record, app)` - car-engine's own look, called by name; a
    # test that sets its own on the engine (`engine._record_problem = broken`) has car-engine ask that one in its place
    # (car-engine `Engine::record_problem_replaced`, set at each call by `_sync`). The test's restore of the engine's own
    # bound method (`engine._record_problem = real`) is the engine's own again.
    def _record_problem(self, record, app):
        found = self._call("record_problem", record, app)
        if found is None:
            return None
        from codex_auto_resume.domain.plug import RecordMove
        return RecordMove(found[0]), found[1], found[2]

    def _record_problem_replaced(self) -> bool:
        found = self.__dict__.get("_record_problem")
        if found is None:
            return False
        own = getattr(found, "__func__", None) is Engine._record_problem and getattr(found, "__self__", None) is self
        return not own

    def _mirror(self, state):
        if not isinstance(state, dict):
            return
        options = state.get("options")
        if isinstance(options, dict):
            self._take_options(options)
        if "policy_values" in state:
            object.__setattr__(self, "policy_values", state["policy_values"])
        if "detection_failed" in state:
            object.__setattr__(self, "detection_failed", state["detection_failed"])
        if "handed_waits" in state:
            object.__setattr__(self, "handed_waits", state["handed_waits"])
        if "usage_cached" in state:
            object.__setattr__(self, "_usage_cached", bool(state["usage_cached"]))
        # Seat coreharness (round 3): the reading reused, `(at, reading)` as the reference holds it; each conversation's
        # last `loaded` answer, in the same dict object the test holds; P7's early window; when the proofs seen queued
        # were last forgotten.
        if "usage_cache" in state:
            held = state["usage_cache"]
            object.__setattr__(self, "_usage_held", None if held is None else (held[0], held[1]))
        if isinstance(state.get("loaded_cache"), dict):
            cached = self.__dict__["_loaded_cache"]
            cached.clear()
            cached.update({thread: (pair[0], pair[1]) for thread, pair in state["loaded_cache"].items()})
        if isinstance(state.get("more_quiet"), list):
            # seat core5: the administrator's quiet windows, a tuple as apply_policy holds them (test_managed)
            object.__setattr__(self, "_more_quiet", tuple(state["more_quiet"]))
        for name in ("early_at", "early_look"):
            if name in state:
                object.__setattr__(self, "_" + name, state[name])
        if "seen_queued_cleared_at" in state:
            at = state["seen_queued_cleared_at"]
            object.__setattr__(self, "_seen_queued_cleared_at", float("-inf") if at is None else at)
        counted = state.get("plug_failures")
        if isinstance(counted, int) and hasattr(self.plug, "failures"):
            # The hooks car-engine asks are counted by car-policy's Guarded; the ones the test's store asks as its
            # ledger (the reference's own Guarded, `engine.plug`) by that one. So `engine.plug.failures` is both: each
            # new failure car-engine counted is added to it (seat corefix).
            seen = self.__dict__.get("_rust_failures", 0)
            if counted > seen:
                self.plug.failures += counted - seen
            object.__setattr__(self, "_rust_failures", counted)

    def _take_options(self, options):
        for name, value in options.items():
            if name == "retry_ladder" and isinstance(value, list):
                value = tuple(value)
            elif name == "recoverable_categories" and isinstance(value, list):
                value = frozenset(value)
            self.options[name] = value

    def _call(self, method, *args):
        with PIPE.lock:
            object.__setattr__(self, "_raised", {})
            sync = self._sync()
            sync["presend_problem"] = self._presend_problem_replaced()     # seat proxy5j2
            try:
                reply = self._request("proxy.call", method=method, args=plain(list(args)), sync=sync)
            finally:
                # seat coreharness: no P12 worker's thread outlives the call (car-engine joined its pool)
                _workers().finish(PIPE, self)
                view = self.__dict__.get("_view")
                if view is not None:
                    view.let_go()
                    object.__setattr__(self, "_view", None)
            self._mirror(reply.get("state") if isinstance(reply, dict) else None)
            self._raise_if(reply)
            return reply.get("result")

    # ------------------------------------------------------------------ what car-engine asks
    def _answer(self, name, args):
        try:
            found = {"value": plain(self._asked(name, args))}
            if os.environ.get("CODEX_AR_ENGINEPROXY_TRACE"):
                sys.stderr.write("ASK %s %s -> %s\n" % (name, str(args)[:160], str(found)[:200]))
            return found
        except Panic as exc:                # this call panics in car-harness, as a Rust seam's would (D15's boundaries)
            return {"panic": str(exc)}
        except Exception as exc:          # handed to car-engine as its class, and raised again here if it leaves
            self._raised[type(exc).__name__] = exc
            return {"raise": type(exc).__name__}

    def _asked(self, name, args):
        kind, _, method = name.partition(".")
        if kind == "store":
            return self._store_call(method, args)
        if kind == "plug":
            return self._plug_call(method, args)
        if kind == "source":
            return self._source_call(method, args)
        if kind == "backend":
            return self._backend_call(method, args)
        if kind == "once":
            return self._once_call(method, args)
        if name == "engine.record_problem":         # seat proxy5f2: the test's own `_record_problem`
            found = self._record_problem(*args)
            return None if found is None else [str(getattr(each, "value", each)) for each in found]
        if name == "clock":
            return self.clock()
        if name == "log":
            thread, event, detail = args
            return self.log(thread, event, tuple(detail) if isinstance(detail, list) else detail)
        if name == "notify":
            return self.notify(*args)
        if name == "home_lock":
            return self.home_lock()
        if name == "engine_state":
            return self.engine_state()
        if name == "connectivity":
            return self.connectivity()
        if name == "draw":
            return self._random.random()
        if name == "environ":
            return os.environ.get(args[0])
        if name == "windows_languages":
            from codex_auto_resume import l10n
            return list(l10n._windows_preferred() or [])
        if name == "local.localtime":
            found = time.localtime(args[0])
            return [found.tm_year, found.tm_mon, found.tm_mday, found.tm_hour, found.tm_min, found.tm_sec,
                    found.tm_wday]
        if name == "local.mktime":
            return time.mktime(tuple(args) + (0, 0, -1))
        if name == "engine.presend_problem":        # seat proxy5j2: the test's own `presend_problem`
            claim, forced = args
            replaced = self.__dict__["presend_problem"]
            found = replaced(claim, forced=True) if forced else replaced(claim)
            return None if found is None else [getattr(each, "value", each) for each in found]
        raise NotImplementedError(name)

    def _store_call(self, method, args):
        store = self.store
        if method == "update":
            key, changes, at, event, flags = args
            values = dict(changes)
            values.update(at=at, event=event)
            if flags:
                values["flags"] = flags
            return store.update(key, **values)
        if method in ("correlate", "release_withdrawn"):
            *head, keywords = args
            return getattr(store, method)(*head, **keywords)
        if method == "records_in":
            states, home_key = args
            return store.records_in(frozenset(states), home_key=home_key)
        if method in ("record_gates", "record_would_send"):
            key, vector, *rest = args
            return getattr(store, method)(key, _gates(vector), *rest)
        if method == "guard_enter":
            held = store.submission_guard(args[0])
            permitted = held.__enter__()
            self._guards.append(held)
            return permitted
        if method == "record_guard_enter":
            record, now = args
            held = store.record_guard(record, self.plug, now)
            permitted = held.__enter__()
            self._guards.append(held)
            return permitted
        if method == "reserve_record":
            record, now, quiet_until = args
            return store.reserve_record(record, now, ledger=self.plug, quiet_until=quiet_until)
        if method == "errand_guard_enter":
            # seat proxy5h: P8's errand guard as the reference's engine hands it (`store.errand_guard(held=
            # self.errand_held)`): this class's `errand_held` as the test has it - car-engine's own, asked back while
            # car-harness waits, unless the test replaced it
            own = getattr(type(self).errand_held, "__advproxy_own__", False)
            held = store.errand_guard(held=(lambda: bool(self._callback(["errand_held"]))) if own else self.errand_held)
            permitted = held.__enter__()
            self._guards.append(held)
            return permitted
        if method == "guard_exit":
            return self._guards.pop().__exit__(None, None, None)
        if method == "reserve_detailed":
            from codex_auto_resume.domain.plug import Point
            key, now, keywords = args
            keywords = dict(keywords, gates=_gates(keywords["gates"]), ledger=self.plug,
                            carried=frozenset(Point(word) for word in keywords["carried"]),
                            caps=tuple(keywords["caps"]),
                            resend=tuple(keywords["resend"]) if keywords["resend"] is not None else None)
            return store.reserve_detailed(key, now, **keywords)
        if method == "release_claim":
            key, target, reason, now, next_retry_at = args
            return store.release_claim(key, target, reason, now, next_retry_at=next_retry_at)
        if method == "register":
            detection, now, keywords = args
            return store.register(detection, now, **keywords)
        if method in ("hold_changed", "hold_waiting"):
            return getattr(store, method)(*args, actor="engine")
        if method == "usage_checked":
            key, now, read, source = args
            return store.usage_checked(key, now, read, source=source)
        return getattr(store, method)(*args)

    # ------------------------------------------------------------------ the plug the test handed (car-harness proxyplug.rs)
    def _plug_call(self, method, args):
        """A hook of the test's own plug, as car-policy's `Guarded` in car-engine asks it: the plug's own method, its
        answer said as car-harness reads it. What it answers with that core runs later is kept here by number."""
        from codex_auto_resume.domain.plug import BACKEND, Alternative, Edition, Point, Surface
        if method == "object":
            number, name, arguments = args
            return self._plug_object(self._plug_objects[number], name, arguments)
        raw = self.plug.plug
        if method in ("records", "tick", "resident"):
            # One view a tick, as the reference's tick hands P8 and P2 the same StoreView (seat coreharness): made at
            # the first hook of an engine call that is handed one, and let go when the call returns.
            view = self.__dict__.get("_view")
            if view is None:
                view = _HarnessView(self)
                object.__setattr__(self, "_view", view)
            args = [view]
        elif method == "sender":
            args = [args[0], BACKEND]
        elif method == "wants":
            args = [Point(args[0])]
        elif method == "surface":
            args = [Surface(args[0]), args[1]]
        elif method == "edition_changed":
            args = [Edition(args[0])]
        elif method == "admission" and args and isinstance(args[0], dict) and isinstance(args[0].get("takes"), list):
            # P17's facts as the reference hands them (engine/relaxed.py): what core would take up is
            # failures.takes' frozenset of Alternatives, not the words the pipe carries (seat corefix).
            facts = dict(args[0], takes=frozenset(Alternative(word) for word in args[0]["takes"]))
            chain = facts.get("chain")
            if isinstance(chain, dict) and isinstance(chain.get("categories"), list):
                # `chain_categories`' sorted tuple, as the reference hands it (seat coreharness)
                facts["chain"] = dict(chain, categories=tuple(chain["categories"]))
            args = [facts] + list(args[1:])
        return self._plug_said(getattr(raw, method)(*args))

    def _plug_said(self, answer):
        from codex_auto_resume.domain.plug import BACKEND, DEFER, Alternative
        if answer is DEFER or answer is BACKEND:
            return {"defer": True}
        if isinstance(answer, Alternative):
            return {"word": answer.value}
        if answer is None or isinstance(answer, (bool, int, float, str, dict, list, tuple, set, frozenset, enum.Enum)):
            return {"value": plain(answer)}
        number = len(self._plug_objects) + 1
        self._plug_objects[number] = answer
        # A method is had only where it can be called, as domain/plug.py's Guarded takes one (`callable(run)`,
        # `callable(send)`, `callable(pools)`, `callable(start)`, `callable(resume)`): an object whose `resume` is 2 is
        # no route there, so it is none here (seat covcases); `takes_words` and `told` are looked up as they are.
        return {"object": number, "has": [name for name in ("run", "send", "pools", "resume", "takes_words", "start",
                                                        "told") if self._has(answer, name)]}

    @staticmethod
    def _has(answer, name):
        """Whether the object answers `name` as the reference looks it up (domain/plug.py; seat coreharness): a callable
        for a method (`callable(run)`, `callable(resume)`, ...), anything there for `takes_words` (read `is True`
        later); a lookup that raises is no such name, as the reference's DEFER."""
        try:
            found = getattr(answer, name, None)
        except Exception:
            return False
        return found is not None if name == "takes_words" else callable(found)

    def _plug_object(self, found, name, arguments):
        if name == "run":
            return {"value": plain(found.run(lambda: _HarnessGuard(self)))}
        if name == "send":
            thread_id, prompt, client_id = arguments
            # plughands.Channel.send: the guard was entered and let go by core (car-engine plugrecords.rs
            # guarded_send), and the plug's own send is called with one already decided (seat corefix).
            sent = (found.send(thread_id, prompt, launch_guard=nullcontext(True)) if client_id is None
                    else found.send(thread_id, prompt, launch_guard=nullcontext(True), client_id=client_id))
            return {"value": plain(sent)}
        if name == "resume":
            thread_id, still, words, client_id = arguments
            handed = {} if words is None else {"words": words, "client_id": client_id}
            # plughands.Route.resume: `still_unloaded` handed only where core gives one (seat coreharness).
            if still:
                handed["still_unloaded"] = lambda: bool(self._callback(["still_unloaded"]))
            return {"value": plain(found.resume(thread_id, launch_guard=nullcontext(True), **handed))}
        if name == "takes_words":
            # domain/plug.py `unloaded`: what the object says, True itself and nothing else - an attribute read, never
            # called, False where it has none (seat coreharness).
            return {"value": getattr(found, "takes_words", False) is True}
        if name == "start":
            return {"value": plain(found.start(arguments[0]))}
        return {"value": plain(getattr(found, name)(*arguments))}

    def _source_call(self, method, args):
        source = self.source
        if method == "latest_failures":
            since, needs_you, admissible, shapes = args
            extra = {"admissible": True, "shapes": True} if admissible else {}
            if needs_you:
                return source.latest_failures(since, needs_you=frozenset(needs_you), **extra)
            return source.latest_failures(since, **extra)
        if method == "passed_over":
            since, before, known = args
            return source.passed_over(since, before, known=frozenset(known))
        if method == "task_facts":
            thread, fingerprint, tokens = args
            keywords = {}
            if fingerprint:
                keywords["fingerprint"] = True
            if tokens:
                keywords["tokens"] = True
            return source.task_facts(thread, **keywords)
        if method == "activity":
            threads, now, booted = args
            return source.activity(tuple(threads), now, booted=booted)
        if method in ("newer_than_engine", "taken"):
            thread, kinds, rest = args
            rest = frozenset(rest) if method == "taken" else rest
            return getattr(source, method)(thread, frozenset(kinds), rest)
        if method == "set_kinds":
            kinds, widened = args
            source.session_kinds = frozenset(kinds)
            source.widened = frozenset(widened)
            return None
        return getattr(source, method)(*args)

    def _backend_call(self, method, args):
        backend = self.backend
        if method == "getattr":
            return getattr(backend, args[0], None)
        if method == "send":
            thread, prompt, key, decided = (list(args) + [None])[:4]
            if key is not None:
                guard = self.store.submission_guard(key)
            else:
                # A guard car-engine entered itself (a P2 record's): the backend is handed it decided (seat corefix).
                guard = nullcontext(decided) if decided is not None else None
            return backend.send(thread, prompt, launch_guard=guard)
        if method == "holder":
            holder = getattr(backend, "holder", None)
            return [False, None] if holder is None else [True, holder(args[0])]
        if method == "paused_goals":
            # Relay mode (engine/relaygoals.py): a backend without its three relay calls sets nothing.
            if any(getattr(backend, name, None) is None for name in ("paused_goals", "goal", "set_goal_active")):
                return [False, None]
            return [True, backend.paused_goals()]
        return getattr(backend, method)(*args)

    def _once_call(self, method, args):
        words = self.once_words
        if method == "prune":
            return words.prune(lambda key: bool(self._callback([key])))
        return getattr(words, method)(*args)

    # ------------------------------------------------------------------ the attributes kept as the reference's
    WATCHER_OPTIONS = {"delivery_timeout_seconds": 300}

    @property
    def _usage_cache(self):
        """car-engine's reused usage reading, `(at, reading)`, or None (seat coreharness round 3: the reading itself, where
        corefix's said only whether there was one)."""
        return self._usage_held if self._usage_cached else None

    @_usage_cache.setter
    def _usage_cache(self, value):
        if value is None:
            self._call("clear_usage_cache")
        else:
            at, reading = value
            self._call("set_usage_cache", [at, reading])

    def _owner(self, thread_id, turn_id):
        """`_owner(thread_id, turn_id)` (engine/detect.py): which of this home's records put its continuation into the
        turn - car-engine's own owner read (seat coreharness round 3)."""
        return self._call("owner", thread_id, turn_id)

    def _sighted(self, key):
        """`_sighted(key)` (engine/resend.py): a record's proof seen in Codex's queue (seat coreharness round 3)."""
        return self._call("sighted", key)

    # ------------------------------------------------------------------ the engine's methods
    def tick(self):
        return self._call("tick")

    def watch(self):
        return self._call("watch")

    def watch_needed(self):
        return self._call("watch_needed")

    def observe_all(self):
        return self._call("observe_all")

    def observe_projections(self):
        return self._call("observe_projections")

    def collect(self):
        return self._call("collect")

    def attempt(self, row):
        return self._call("attempt", row)

    def observe(self, row):
        return self._call("observe", row)

    def apply_policy(self, values, managed=None) -> None:
        from codex_auto_resume import managed as admin
        held = managed if isinstance(managed, admin.Managed) else None
        self._call("apply_policy", values, held)
        self.managed = held if held is not None else admin.NONE

    def after_sleep(self, since, slept):
        return self._call("after_sleep", since, slept)

    def activity(self, threads=()):
        return self._call("activity", list(threads))

    def waiting_state(self, row):
        """`waiting_state(row)`: the wait a record goes back to (seat corefix)."""
        return self._call("waiting_state", row)

    def compaction(self, row, turn) -> bool:
        """`compaction(row, turn)`: whether a later turn of a full window's record is a compaction alone (seat corefix)."""
        return self._call("compaction", row, turn)

    def usage(self):
        """`usage()`: the backend's reading, reused for 30 seconds - car-engine's own cache (seat corefix)."""
        return self._call("usage")

    def last_usage(self):
        found = self._call("last_usage")
        return None if found is None else (found[0], found[1])

    def limits(self):
        return self._call("limits")

    def capacity_limits(self):
        return self._call("capacity_limits")

    def recovers(self, category):
        return self._call("recovers", category)

    def presend_problem(self, claim, forced=False):
        found = self._call("presend_problem", claim, forced)
        return None if found is None else tuple(found)

    # seat proxy5j2: a test that sets its own `presend_problem` on the engine (`engine.presend_problem = lambda claim:
    # ...`) has car-engine ask that one in its own last look's place before a send (car-engine
    # `Engine::presend_problem_replaced`, set at each call from `_call`'s sync), called as the reference's dispatch calls
    # it - `forced=True` only where forced. The engine's own bound method put back is its own again.
    def _presend_problem_replaced(self) -> bool:
        found = self.__dict__.get("presend_problem")
        if found is None:
            return False
        own = getattr(found, "__func__", None) is Engine.presend_problem and getattr(found, "__self__", None) is self
        return not own

    def detection_since(self, settings):
        return self._call("detection_since", settings)

    def not_taken_up(self, record):
        found = self._call("not_taken_up", record)
        return None if found is None else tuple(found)

    def valid_interruption(self, row):
        return self._call("valid_interruption", row)

    def proof(self, row):
        return self._call("proof", row)

    def persons_turns(self, thread, turns):
        return self._call("persons_turns", thread, list(turns))

    def foreign(self, row, turn):
        return self._call("foreign", row, turn)

    def fresh_throughout(self, thread_id, since):
        return self._call("fresh_throughout", thread_id, since)

    def tier(self, thread_id):
        return self._call("tier", thread_id)

    def allowed(self, row):
        return self._call("allowed", row)

    def observing(self, settings):
        return self._call("observing", settings)

    def quiet_until(self, now):
        return self._call("quiet_until", now)

    def errand_held(self):
        """car-engine's `errand_held()` (seat proxy5h): what P8's errand guard asks besides the store's own reading, as
        the reference's `store.errand_guard(held=self.errand_held)` - a test's patch of it on this class is what that
        guard meets (`_store_call` "errand_guard_enter")."""
        return self._call("errand_held")

    errand_held.__advproxy_own__ = True

    def delay_for(self, attempt):
        return self._call("delay_for", attempt)

    def first_delay(self, category):
        return self._call("first_delay", category)

    def chain_categories(self, row):
        """`chain_categories(row)` (engine/relaxed.py): every kind of failure back to the chain's origin, as a sorted tuple,
        or None (seat coreharness)."""
        found = self._call("chain_categories", row)
        return None if found is None else tuple(found)

    def caps(self, relaxed=None):
        return tuple(self._call("caps", relaxed))

    def close(self):
        PIPE.let_go(self._session)


Engine.rust_core = "car-engine"
# The constructor says the parameters it hands on (a test reading its signature reads the reference's own).
Engine.__init__.__signature__ = __import__("inspect").signature(Engine._open)


def install(module) -> None:
    """Put the proxy in place of `codex_auto_resume.engine.Engine` (the package just loaded).

    Seat corefix: the reference's OptionsMixin.__init__ - which only the reference Engine runs, and the reference
    Engine is never built once this is in place - becomes the proxy's `_open`, and the proxy's constructor calls it, so
    a harness that patches that one function to count engines, record their backend's calls and hand them a plug
    (tests/neutral.py, tests/callrecord.py) sees car-engine's engines built; and the class says it is the engine
    package's Engine (its module and name), as tests/test_srcscan.py asks of the package's own names."""
    from codex_auto_resume.engine import options as reference_options
    Engine.WATCHER_OPTIONS = reference_options.WATCHER_OPTIONS
    if not getattr(reference_options.OptionsMixin.__init__, "rust_core", None):
        opened = Engine.__dict__["_open"]
        opened.rust_core = "car-engine"
        reference_options.OptionsMixin.__init__ = opened
    Engine.__module__, Engine.__qualname__ = module.__name__, "Engine"
    if getattr(module, "Engine", None) is not Engine:
        Engine.__wrapped__ = getattr(module, "Engine", None)
        module.Engine = Engine
    # Seat coreharness: `car-harness serve` is started here, as the engine package loads - before any test runs - and
    # not at the first engine. Its start is this harness's cost, not an engine's (the reference's engine is a class,
    # built in microseconds), and it was being paid inside the first engine's caller: checkup's 10-second budget
    # (test_checkup, test_neutral_plug_4) counted it - 0.1 s warm, 1.7 s at a freshly built exe's first start and 7 s
    # under load on this PC, measured with cProfile around checkup.run. One that cannot start here starts at the first
    # engine instead, which then says why.
    try:
        PIPE.start()
    except OSError:
        pass
