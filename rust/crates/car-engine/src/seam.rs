//! What the engine is handed: its store, its reader of Codex, its backend, and the few things of the watcher's it asks.
//!
//! The reference engine is handed duck-typed objects (`Engine(store, source, backend, ...)`) and imports none of
//! their modules (`tests/test_stack.py` EDGES: engine reaches codex, machine, policy, scheduler and words only). Here
//! each is a trait, keyword for keyword the methods the engine calls, so that:
//!
//! * [`Store`] - car-store's `Store` is implemented over it by whoever holds both (the harness's `EngineStore` today,
//!   car-watcher at its seat): cargo gives car-engine no edge to car-store, as the reference has none.
//! * [`Source`] - car-codex's `LocalSource` as the engine reads it, with the two pure readers of a failure the reference's
//!   engine imports from `codex/payload.py` (`detect`, `admissible`): implemented over car-codex where the engine is
//!   wired (car-watcher's `join::codex::CodexSource`), and by any stand-in.
//! * [`Backend`] - the S3.3 seam (`codex/transport.py`, `appserver.py`, `pairing.py`). Every call and attribute the
//!   engine reads of the reference's `Backend` is a method here, an attribute the reference reads with
//!   `getattr(backend, name, default)` a method whose default is that default. car-watcher's `join::codex::Transport`
//!   implements it over car-codex's `transport::Backend`.
//!
//! B17 (seat a1b17): car-engine names no crate that reads Codex. The reference's engine imports `codex.payload`
//! (test_stack's EDGES allow engine -> codex); here those readers are asked of the [`Source`] the engine is handed, and
//! the adapters over car-codex live in the crate that wires the engine.
//! * [`OnceWords`] - `control/oncewords.py`'s file of a person's words for this time (car-control's, later).
//!
//! Every method answers `Py`: the class of the exception the reference would raise, caught where it catches one.

use std::collections::BTreeSet;

use car_machine::json::{Map, Str, Value};
use car_machine::pyval::Py;
use car_policy::classify::gates::{Limits, Vector};
use car_policy::plug::Point;

pub use car_scheduler::{Correlate, Row, Withdrawn};

/// `store.reserve_detailed(...)`'s keywords. `ledger` is the engine's plug - here `plugged`, whether it is not NULL's
/// (`not ledger.null`), which decides every plug branch of the claim - and `carried` what the send carries of its
/// answers, which its ledger pays for (P11, asked by car-store's `reserve_ledgered` for a plugged claim only).
#[derive(Clone, Debug)]
pub struct Claim {
    pub plugged: bool,
    pub limits: Limits,
    pub gates: Vector,
    pub carried: BTreeSet<Point>,
    pub quiet_until: Option<f64>,
    pub relaxed: Option<String>,
    pub resend: Option<(f64, f64)>,
    pub forced: bool,
    pub caps: (f64, f64),
}

/// `store.register(detection, now, ...)`'s keywords.
#[derive(Clone, Debug)]
pub struct Register {
    pub state: String,
    pub next_retry_at: f64,
    pub owner_id: Option<String>,
    pub failed_turn_progress: Value,
    pub legacy_carry: Value,
    pub limits: Limits,
    pub hold: Value,
    pub home_key: String,
    pub task_print: Value,
    pub context_tokens: Value,
}

/// (claimed, refusing gate, reason).
pub type Claimed = (bool, Option<String>, Option<String>);

/// The engine's store: the reference's `Store` methods the engine calls, beyond the watch's.
pub trait Store: car_scheduler::Store {
    fn record_gates(&self, interruption_id: &str, gates: &Vector, now: f64) -> Py<()>;
    fn record_would_send(
        &self,
        interruption_id: &str,
        gates: &Vector,
        now: f64,
        next_retry_at: f64,
    ) -> Py<bool>;
    /// `with store.submission_guard(key) as permitted:` - `body` runs inside the write lock.
    fn submission_guard(
        &self,
        interruption_id: &str,
        body: &mut dyn FnMut(bool) -> Value,
    ) -> Py<Value>;
    fn recent_claims(&self, thread_id: &str, since: f64) -> Py<Vec<Value>>;
    fn recent_claim_count(&self, thread_id: &str, since: f64) -> Py<i64>;
    fn others_in_flight(&self, thread_id: &str, exclude: &str) -> Py<i64>;
    fn reserve_detailed(&self, interruption_id: &str, now: f64, claim: &Claim) -> Py<Claimed>;
    fn release_claim(
        &self,
        interruption_id: &str,
        target: &str,
        reason: &str,
        now: f64,
        next_retry_at: Option<f64>,
    ) -> Py<bool>;
    fn claimed_on_thread(&self, thread_id: &str) -> Py<Vec<Row>>;
    fn chain_parent(
        &self,
        thread_id: &str,
        turn_id: &str,
        owner_id: Option<&str>,
    ) -> Py<Option<Row>>;
    fn register(&self, detection: &Row, now: f64, options: &Register) -> Py<bool>;
    fn thread_tier(&self, thread_id: &str) -> Py<Value>;
    fn enrol_conversation(&self, thread_id: &str, tier: &str, now: f64) -> Py<bool>;
    fn hold_changed(&self, interruption_id: &str, task_print: &Value, now: f64) -> Py<bool>;
    fn hold_waiting(&self, interruption_ids: &[String], hold: &str, now: f64) -> Py<i64>;
    fn cancel_waiting(&self, interruption_ids: &[String], now: f64, reason: &str)
    -> Py<Vec<Value>>;
    fn open_objection_window(&self, interruption_id: &str, until: f64, now: f64) -> Py<bool>;
    fn raise_notice(&self, notice_key: &str, thread_id: &str, kind: &str, now: f64) -> Py<bool>;
    fn watcher_status(&self) -> Py<Option<Row>>;
    fn usage_checks_asked(&self, now: f64) -> Py<Row>;
    fn usage_not_checked(&self, interruption_id: &str, now: f64, why: &str) -> Py<()>;
    fn usage_check_taken(&self, interruption_id: &str) -> Py<Value>;
    fn usage_checked(
        &self,
        interruption_id: &str,
        now: f64,
        read: &str,
        source: &Value,
    ) -> Py<Option<Row>>;
    fn early_check_asked(&self, now: f64) -> Py<bool>;
    fn early_check_taken(&self) -> Py<()>;
    /// `with store.errand_guard(held=held) as permitted:` (P8's errand, store/plugclaims.py): `body` runs inside the
    /// write lock; `held` is asked there only where the store permits. A store that has none raises AttributeError,
    /// which the errand meets as the reference's raise.
    fn errand_guard(
        &self,
        _held: &mut dyn FnMut() -> Py<bool>,
        _body: &mut dyn FnMut(bool) -> Value,
    ) -> Py<Value> {
        Err("AttributeError")
    }
    /// `reserve_detailed(..., ledger=plug)`: the claim with the plug's ledger asked last (P11). A store that cannot
    /// ask it claims as with a ledger that defers.
    fn reserve_ledgered(
        &self,
        interruption_id: &str,
        now: f64,
        claim: &Claim,
        _ledger: &car_policy::plug::Guarded,
    ) -> Py<Claimed> {
        self.reserve_detailed(interruption_id, now, claim)
    }
    /// `reserve_record(record, now, ledger=plug, quiet_until=...)` (P2, store/plugclaims.py). AttributeError where the
    /// store has none: the record costs itself (`plug_record_check_failed`).
    fn reserve_record(
        &self,
        _record: &Map,
        _now: f64,
        _ledger: &car_policy::plug::Guarded,
        _quiet_until: Option<f64>,
    ) -> Py<Claimed> {
        Err("AttributeError")
    }
    /// `with store.record_guard(record, plug, now) as permitted:` - `body` runs inside the write lock.
    fn record_guard(
        &self,
        _record: &Map,
        _ledger: &car_policy::plug::Guarded,
        _now: f64,
        _body: &mut dyn FnMut(bool) -> Value,
    ) -> Py<Value> {
        Err("AttributeError")
    }
}

/// The engine's reader of Codex: `LocalSource`'s methods the engine calls, beyond the watch's.
pub trait Source: car_scheduler::Source {
    fn latest(&self, thread_id: &str) -> Py<Option<Map>>;
    fn progress(&self, thread_id: &str, after_ordinal: &Value) -> Py<Map>;
    /// `latest_failures(since, needs_you=..., admissible=..., shapes=...)`.
    fn latest_failures(
        &self,
        since: f64,
        needs_you: &[&str],
        admissible: bool,
        shapes: bool,
    ) -> Py<Vec<Map>>;
    fn passed_over(&self, since: f64, before: f64, known: &BTreeSet<String>) -> Py<Map>;
    /// b2fix (beta.2 review): `passed_over` for a look that comes back every minute (NU5's unknown labels): Codex's
    /// reader remembers each failed turn's owner for the watcher's run (`LocalSource::passed_over_remembered`); a
    /// source that keeps nothing answers `passed_over`'s.
    fn passed_over_remembered(&self, since: f64, before: f64, known: &BTreeSet<String>) -> Py<Map> {
        self.passed_over(since, before, known)
    }
    fn reset_hint(&self, thread_id: &str, turn_id: &str) -> Py<Map>;
    /// v0.6.27 beta (seat nu-a, NU6): `LocalSource::failure_snapshot` - the rate-limit snapshot before a failed turn
    /// whose error tag this version does not know. A source that keeps no rollouts (the proxy's, the reference's
    /// stand-ins) answers the unknown hint (car-codex's `payload::unknown_reset()`), so nothing is ever corroborated
    /// there and its traces stay v0.6.26's. No default: the hint is car-codex's value, which the engine does not name
    /// (B17), so each source answers it (seat intodev).
    fn failure_snapshot(&self, thread_id: &str, turn_id: &str) -> Py<Map>;
    /// Seat b2red: whether this source can say what the usage was at a failure's time (`failure_snapshot`), and so
    /// whether NU6 may corroborate a failure it brings. Only the product's reader can (`Codex`); a source that answers
    /// the unknown hint is never asked for `unknown` failures or their shapes, so at the defaults it is asked v0.6.26's
    /// read exactly (`latest_failures(since)`, the tag's test_needs_you, test_plug_points and test_engine test_06).
    fn corroborates(&self) -> bool {
        false
    }
    fn turn_markers(&self, thread_id: &str, turn_id: &str, markers: &[String]) -> Py<Vec<String>>;
    fn turn_progress(&self, thread_id: &str, turn_id: &str) -> Py<Option<bool>>;
    fn turn_observation(&self, thread_id: &str, turn_id: &str, marker: &str) -> Py<Map>;
    fn marker_presence(&self, thread_id: &str, marker: &str) -> Py<Map>;
    fn projection(&self, thread_id: &str) -> Py<Map>;
    fn project_key(&self, thread_id: &str) -> Py<Option<String>>;
    fn task_facts(&self, thread_id: &str, fingerprint: bool, tokens: bool) -> Py<Map>;
    fn stalled_turns(&self, since: f64, quiet_seconds: f64, now: f64) -> Py<Vec<Map>>;
    fn activity(&self, threads: &[String], now: f64, booted: &Value) -> Py<Map>;
    fn newer_than_engine(
        &self,
        thread_id: &str,
        kinds: &BTreeSet<String>,
        engine_version: &Value,
    ) -> Py<bool>;
    fn taken(
        &self,
        thread_id: &str,
        kinds: &BTreeSet<String>,
        widened: &BTreeSet<String>,
    ) -> Py<bool>;
    /// `source.session_kinds = kinds; source.widened = widened` (engine/kinds.py).
    fn set_kinds(&mut self, kinds: &BTreeSet<String>, widened: &BTreeSet<String>);
    /// `codex.payload.detect(row)`: the failure a row of `latest`/`latest_failures` records, or None. Pure: it reads
    /// the row it is handed and nothing of Codex.
    fn detect(&self, row: &Value) -> Py<Option<Map>>;
    /// `codex.payload.admissible(row)`: the failure of a row that P17's admission may take up, or None. Pure.
    fn admissible(&self, row: &Value) -> Py<Option<Map>>;
    /// `codex.payload.needing(row, kinds)`: the failure of a row whose category is one of `kinds`, or None (NU6 reads
    /// a corroborated failure's turn, which Codex's history still calls unknown, with it). Pure.
    fn needing(&self, row: &Value, kinds: &[&str]) -> Py<Option<Map>>;
}

/// The launch guard a send is handed (`store.submission_guard(key)`): entered once, `body` run with whether the
/// launch is permitted, inside the store's write lock. The launch itself is the body: a backend starts `codex queue`
/// inside it, as codex/transport.py does inside `with launch_guard as permitted:`, so a Cancel, a Pause or a
/// conversation switched off that commits a moment before cannot be launched past. A backend that reads the permission
/// and launches after `enter` returns sends under a doubt the reference holds.
pub trait LaunchGuard {
    fn enter(&self, body: &mut dyn FnMut(bool) -> Value) -> Py<Value>;
    /// The record whose `store.submission_guard(key)` this is, where there is one: what a backend that is handed the
    /// reference's own guard object (the scenario proxy's, asked back over a pipe) builds it from.
    fn key(&self) -> Option<&str> {
        None
    }
}

/// The Codex processes: `codex queue`, the App Server's queue delete, the loaded-thread inventory and the usage probe
/// (`codex/transport.py` `Backend`, S3.3's). The defaults are what `getattr(backend, name, default)` reads of a backend
/// without that attribute.
pub trait Backend {
    /// `app_identity()`: the app's process identity, or `None` (`Value::Null`).
    fn app_identity(&self) -> Py<Value>;
    /// `loaded(thread_id, app_identity)`: "loaded", "notLoaded", "elsewhere" or "unknown".
    fn loaded(&self, thread_id: &str, app_identity: &Value) -> Py<Value>;
    /// `usage()`: `{"available", "reset_at", "limit_type", "reason"}`.
    fn usage(&self) -> Py<Value>;
    /// `send(thread_id, prompt, launch_guard=...)`: `{"outcome", ...}` (anything else is unknown).
    fn send(&self, thread_id: &str, prompt: &Str, launch_guard: &dyn LaunchGuard) -> Py<Value>;
    /// `delete_queue(thread_id, queue_id)`: only `True` is a delete.
    fn delete_queue(&self, thread_id: &str, queue_id: &str) -> Py<Value>;
    /// `app_look` (#58's follow-up): "unmatched" where the last look found the app's process and no server.
    fn app_look(&self) -> Value {
        Value::Null
    }
    /// `app_unmatched_reason` (v0.6.26).
    fn app_unmatched_reason(&self) -> Value {
        Value::Null
    }
    /// `protocol_results` (v0.6.26): method -> (result, time) of the helper's last answers.
    fn protocol_results(&self) -> Value {
        Value::Null
    }
    /// `session_holder` (v0.6.16-beta.4): the pid and creation time of the session `loaded` found holding a
    /// conversation elsewhere.
    fn session_holder(&self) -> Value {
        Value::Null
    }
    /// `engine_version`: the engine's `codex --version`.
    fn engine_version(&self) -> Value {
        Value::Null
    }
    /// `holder(thread_id)`, or `None` for a backend with no such call (then "unknown").
    fn holder(&self, _thread_id: &str) -> Option<Py<Value>> {
        None
    }
    /// `send` as a worker may call it beside others (P12, engine/launches.rs): the backend's send bound so that it can
    /// run on another thread. None where this backend's send cannot leave the tick thread: its sends go inline.
    fn worker_send(&self) -> Option<WorkerSend> {
        None
    }
    /// Relay mode (`engine/relaygoals.py`): `Goals(backend.codex_home).paused()` - each paused goal as
    /// `[thread_id, goal_id, updated_at_ms]`, never what it says - or `None` for a backend with no Codex home or no `set_goal_active`
    /// (then relay mode sets nothing). An error is `GoalsUnavailable`.
    fn paused_goals(&self) -> Option<Py<Value>> {
        None
    }
    /// Relay mode: `Goals(backend.codex_home).read(thread_id)` as `[goal_id, status]`, `None` (`Value::Null`) where the
    /// conversation has no goal. An error is `GoalsUnavailable`.
    fn goal(&self, _thread_id: &str) -> Py<Value> {
        Ok(Value::Null)
    }
    /// Relay mode: `backend.set_goal_active(thread_id)` - only `True` is an answer without an error.
    fn set_goal_active(&self, _thread_id: &str) -> Py<Value> {
        Ok(Value::Bool(false))
    }
}

/// The backend's send as a worker calls it: `send(thread_id, prompt, launch_guard=...)`.
pub type WorkerSend =
    std::sync::Arc<dyn Fn(&str, &Str, &dyn LaunchGuard) -> Py<Value> + Send + Sync>;

/// One backend held by the engine and by whoever built it (the watcher's App keeps `self._backend` beside the engine
/// that drives it: the evaluator, the layout watch and `engine_moved` read the same object).
impl<T: Backend + ?Sized> Backend for std::sync::Arc<T> {
    fn app_identity(&self) -> Py<Value> {
        (**self).app_identity()
    }
    fn loaded(&self, thread_id: &str, app_identity: &Value) -> Py<Value> {
        (**self).loaded(thread_id, app_identity)
    }
    fn usage(&self) -> Py<Value> {
        (**self).usage()
    }
    fn send(&self, thread_id: &str, prompt: &Str, launch_guard: &dyn LaunchGuard) -> Py<Value> {
        (**self).send(thread_id, prompt, launch_guard)
    }
    fn delete_queue(&self, thread_id: &str, queue_id: &str) -> Py<Value> {
        (**self).delete_queue(thread_id, queue_id)
    }
    fn app_look(&self) -> Value {
        (**self).app_look()
    }
    fn app_unmatched_reason(&self) -> Value {
        (**self).app_unmatched_reason()
    }
    fn protocol_results(&self) -> Value {
        (**self).protocol_results()
    }
    fn session_holder(&self) -> Value {
        (**self).session_holder()
    }
    fn engine_version(&self) -> Value {
        (**self).engine_version()
    }
    fn holder(&self, thread_id: &str) -> Option<Py<Value>> {
        (**self).holder(thread_id)
    }
    fn worker_send(&self) -> Option<WorkerSend> {
        (**self).worker_send()
    }
    fn paused_goals(&self) -> Option<Py<Value>> {
        (**self).paused_goals()
    }
    fn goal(&self, thread_id: &str) -> Py<Value> {
        (**self).goal(thread_id)
    }
    fn set_goal_active(&self, thread_id: &str) -> Py<Value> {
        (**self).set_goal_active(thread_id)
    }
}

/// A person's words for this time (`control/oncewords.py`'s `OnceWords`).
pub trait OnceWords {
    fn words(&self, interruption_id: &str) -> Py<Value>;
    /// True, False, or None for a file that cannot be had.
    fn unchanged(&self, interruption_id: &str, seen: &Value) -> Py<Value>;
    fn remove(&self, interruption_id: &str) -> Py<Value>;
    fn restore(&self, interruption_id: &str, words: &Value) -> Py<()>;
    /// `prune(keep)`: every entry `keep` refuses is deleted; an error of `keep` ends the prune with it.
    fn prune(&self, keep: &mut dyn FnMut(&str) -> Py<bool>) -> Py<()>;
}
