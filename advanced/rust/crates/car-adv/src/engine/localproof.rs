//! The local evidence store (v0.6.27 beta; NO-UPKEEP-PLAN NU2, NARROW-TRY-DESIGN section 3, seat nu2): what this PC has
//! seen of each narrowed route on each Codex engine, kept in `localproof.json` beside `autocheck.json` and `goaltries.json`.
//!
//! No reference: v0.6.26 has no such file and narrows every part a measurement has not passed on the engine in force.
//! This module is the store and the maintainer's rules over it; it is wired into no capability (seats NT0-NT4 do that) beyond
//! the read API here and the statement's `local` field (`arming.rs`, through `seam::Edges::local_proofs`).
//!
//! The maintainer's rules (DECISIONS.md "The seven narrowed capabilities", 2026-12-02, Q-A and Q-B; "The product's goal"):
//!
//! * **Evidence may OPEN a wider route, never close one the tag opens.** A route gated by evidence ([`Gate::Evidence`])
//!   opens on an engine after `k` verified outcomes in a row there with none unknown ([`Record::streak`]); one
//!   contradiction or one unknown puts it back to the narrow route (the streak starts again from nought); a file that is
//!   there but cannot be read, or one write that failed, puts every evidence-gated route back for the process.
//! * **A tried route (maintainer 2026-12-04, Q-C revised: reset_credit's automatic spend, [`Gate::Tried`]) is wide on an engine
//!   with nothing recorded** - its first use there is the try, begun here before it acts and verified as it goes - and
//!   after one verified outcome in a row; a contradiction or an unknown narrows it until the next verified one. The
//!   unreadable file, a failed write and every FAIL here still narrow it, as every evidence-gated route.
//! * **Never a hidden capability.** [`ROUTES`] names capabilities of `registry::definitions()` only (a test holds it);
//!   nothing here is read by `registry::offered` - hidden ones are let out by the build's table alone, as v0.6.26.
//! * **Never over a FAIL on the engine in force.** [`standing`] reads the table (build + data in force) as `arming`'s
//!   `verdict` does; a FAIL made on the engine in force (or where that engine cannot be told) is [`Standing::FailHere`]
//!   and every [`decide`] answer for it is the narrow route.
//! * **Q-B: an older engine's FAIL no longer narrows a newer one where the capability checks itself.** A FAIL made on
//!   another engine is [`Standing::FailElsewhere`], which [`decide`] reads as unsettled: the route's own gate decides.
//! * A PASS on the engine in force is v0.6.26's wide route; the file is not consulted.
//!
//! Content-free: a record is (route, engine version, counts, the last outcome word and when); an attempt in flight is a
//! digest of a token the caller makes (never a conversation id, never words, never a path). Read and written outside
//! every launch guard and every SQLite transaction: the store holds only its own mutex, and touches no database (REVIEW-gf
//! GFR-N1's lesson - a caller wires it where it wires `goaltries.json`, after core lets the guard go).
//!
//! GF-R's file lessons, built in from the start (REVIEW-gf GFR-2, GFR-3, GFR-3n):
//!
//! * a file that is there but cannot be read or is damaged is REFUSED: read as empty, never overwritten, every
//!   evidence-gated route narrow until the process restarts (only a missing file is the empty one);
//! * caps never drop an attempt in flight: past [`IN_FLIGHT_LIMIT`] a new [`LocalProof::begin`] is refused (the caller
//!   takes the narrow route); the engines' cap drops whole engines, oldest moved first, which can only CLOSE their routes;
//! * an attempt still in the file when the process starts (its outcome never written: a restart, a lost write) is counted
//!   UNKNOWN for its route and engine - so a write lost after an attempt on a wide route closes that route at the next
//!   start instead of leaving a stale "open" behind (GFR-2's "file behind the process").

use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::sync::{Mutex, PoisonError};

use car_config::Paths;
use car_machine::json::{Map, Value};

use crate::jsonx::{int, maybe_text, object, text};
use crate::measured::Table;
use crate::vocabulary::{Measurement, Verdict};

/// The file's name, in the installation's advanced folder (the purge takes it with the folder's other files).
pub const FILE: &str = "localproof.json";
/// What the file says it is.
pub const FORMAT: &str = "car-local-proof/1";
/// At most this many engines' records (every route of an engine goes together, the engine moved longest ago first).
pub const ENGINES_LIMIT: usize = 8;
/// At most this many attempts in flight; past it [`LocalProof::begin`] refuses and nothing in flight is ever dropped.
pub const IN_FLIGHT_LIMIT: usize = 32;
/// An attempt's life: core's `unknown_reconcile_window_seconds`. One older is UNKNOWN.
pub const ENTRY_LIFE_SECONDS: f64 = 86_400.0;
/// A file larger than this is read as damaged.
pub const MAX_BYTES: u64 = 131_072;
/// The verified outcomes in a row an evidence-gated route needs where the design names no other number (NO-UPKEEP-PLAN
/// question 1's recommendation, K = 3 per route per engine, taken by the maintainer's Q-A).
pub const K: u32 = 3;

/// How a narrowed route widens on an engine its measurement did not pass on.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Gate {
    /// After `k` verified outcomes in a row on the engine, none unknown, none contradicted (Q-A).
    Evidence { k: u32 },
    /// Seat rcnow (maintainer 2026-12-04, Q-C revised "일단 우리 앱이 바로 시도"): wide on an engine with nothing recorded
    /// (UNTRIED - the route's first use there is the try, verified as it goes), wide after one verified outcome in a row
    /// (PROVEN), narrow after a contradiction or an unknown until the next verified one (NARROWED).
    Tried,
    /// The capability checks itself on every look (or a person starts it and its outcome is read back): it widens at
    /// once on an unsettled engine (Q-B, Q-E); the records are shown, never decide.
    SelfChecked,
}

/// One narrowed route: the closed list the store knows.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum Route {
    /// reset_credit (MR): a due rule spends on its own (Q-C revised 2026-12-04: tried at once on an untried engine,
    /// verified; a contradiction or an unknown narrows it until a verified spend - a person's own - opens it again).
    ResetCreditAutoSpend,
    /// keep_going (MK): the person's count instead of three (KG).
    KeepGoingFullCount,
    /// parallel_dispatch (MQ): the person's Workers at once (Q-E, not the ramp).
    ParallelWorkers,
    /// prompt_queue (MT): After this turn without the "unproven" mark (PQ; the route already runs).
    PromptQueueAfterTurn,
    /// subagent_parent (MS): 5b, the follow-up of its own (SP).
    SubagentFollowUp,
    /// usage_analytics (MTOK): rollouts per day (UA).
    AnalyticsPerDay,
    /// account_switch (MALR): the Sign out / Sign in / Restart button (AS).
    AccountSwitchButton,
    /// goal_continuation (M2b): #70's Goal channel try (GF2; Q-B "and M2b").
    GoalChannel,
}

/// One route's place: its capability, the measurement that narrows it, its gate.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct RouteDef {
    pub route: Route,
    pub name: &'static str,
    pub capability: &'static str,
    pub measurement: Measurement,
    pub gate: Gate,
}

/// Every route the store knows, in the order the statement lists them.
pub const ROUTES: &[RouteDef] = &[
    RouteDef {
        route: Route::ResetCreditAutoSpend,
        name: "reset_credit.auto_spend",
        capability: "reset_credit",
        measurement: Measurement::Mr,
        // Q-C revised (maintainer 2026-12-04, "일단 우리 앱이 바로 시도"): the app tries the automatic spend itself on a Codex
        // where nothing is recorded, and that spend is verified as a person's is (seat rcnow; 12-02's "after the person's
        // own first spend" replaced).
        gate: Gate::Tried,
    },
    RouteDef {
        route: Route::KeepGoingFullCount,
        name: "keep_going.full_count",
        capability: "keep_going",
        measurement: Measurement::Mk,
        gate: Gate::Evidence { k: K },
    },
    RouteDef {
        route: Route::ParallelWorkers,
        name: "parallel_dispatch.workers",
        capability: "parallel_dispatch",
        measurement: Measurement::Mq,
        gate: Gate::SelfChecked,
    },
    RouteDef {
        route: Route::PromptQueueAfterTurn,
        name: "prompt_queue.after_turn",
        capability: "prompt_queue",
        measurement: Measurement::Mt,
        gate: Gate::SelfChecked,
    },
    RouteDef {
        route: Route::SubagentFollowUp,
        name: "subagent_parent.follow_up",
        capability: "subagent_parent",
        measurement: Measurement::Ms,
        gate: Gate::SelfChecked,
    },
    RouteDef {
        route: Route::AnalyticsPerDay,
        name: "usage_analytics.per_day",
        capability: "usage_analytics",
        measurement: Measurement::Mtok,
        gate: Gate::SelfChecked,
    },
    RouteDef {
        route: Route::AccountSwitchButton,
        name: "account_switch.button",
        capability: "account_switch",
        measurement: Measurement::Malr,
        gate: Gate::SelfChecked,
    },
    RouteDef {
        route: Route::GoalChannel,
        name: "goal_continuation.goal_channel",
        capability: "goal_continuation",
        measurement: Measurement::M2b,
        gate: Gate::SelfChecked,
    },
];

/// The routes whose outcomes something writes into [`FILE`]: Diagnostics' `local_proof` has an entry for these alone (seat
/// b6fix, "hide what cannot work"), so it never says "none yet" of a route that is never counted. Absent, as nothing
/// records them: the account switch's button (the Dashboard runs it; the watcher is the file's only writer) and parallel
/// workers (a self-checked stand, read on every look, never recorded). The Goal channel keeps its tries in
/// `goaltries.json` and has an entry only where the file holds a record of it. A route that starts recording joins here.
pub const RECORDING: &[Route] = &[
    Route::ResetCreditAutoSpend,
    Route::KeepGoingFullCount,
    Route::PromptQueueAfterTurn,
    Route::SubagentFollowUp,
    Route::AnalyticsPerDay,
];

impl Route {
    /// The route's definition.
    pub fn def(self) -> &'static RouteDef {
        ROUTES
            .iter()
            .find(|each| each.route == self)
            .unwrap_or(&ROUTES[0])
    }

    pub fn as_str(self) -> &'static str {
        self.def().name
    }

    pub fn parse(text: &str) -> Option<Route> {
        ROUTES
            .iter()
            .find(|each| each.name == text)
            .map(|each| each.route)
    }

    /// The routes of one capability, in [`ROUTES`]' order.
    pub fn of(capability: &str) -> Vec<Route> {
        ROUTES
            .iter()
            .filter(|each| each.capability == capability)
            .map(|each| each.route)
            .collect()
    }
}

/// What one look, send or reading came to on a route.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Outcome {
    /// Its effect was seen, as the measurement would have seen it.
    Verified,
    /// Its effect was seen NOT to hold (the measurement would have failed).
    Contradicted,
    /// Its effect could not be told.
    Unknown,
    /// No result (cancelled, paused, taken back by a person): nothing is counted.
    Void,
}

impl Outcome {
    pub const fn as_str(self) -> &'static str {
        match self {
            Outcome::Verified => "verified",
            Outcome::Contradicted => "contradicted",
            Outcome::Unknown => "unknown",
            Outcome::Void => "void",
        }
    }

    fn parse(text: &str) -> Option<Outcome> {
        [Outcome::Verified, Outcome::Contradicted, Outcome::Unknown]
            .into_iter()
            .find(|outcome| outcome.as_str() == text)
    }
}

/// One route on one engine.
#[derive(Clone, Debug, PartialEq)]
pub struct Record {
    pub route: Route,
    pub engine: String,
    pub verified: i64,
    pub contradicted: i64,
    pub unknown: i64,
    /// Verified outcomes since the last contradiction or unknown (what opens an evidence-gated route).
    pub streak: i64,
    pub last: Option<Outcome>,
    pub last_at: Option<f64>,
}

/// One attempt in flight: a route taken whose outcome is awaited.
#[derive(Clone, Debug, PartialEq)]
pub struct Attempt {
    pub key: String,
    pub route: Route,
    pub engine: String,
    pub at: f64,
}

/// The whole file. `records` are kept in the order their engine last moved (the newest last).
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Proofs {
    pub records: Vec<Record>,
    pub pending: Vec<Attempt>,
}

/// `sha256(text)` as hex, its first `count` digits.
fn digest(text: &str, count: usize) -> String {
    let mut found = car_machine::hash::hex(&car_machine::hash::sha256(text.as_bytes()));
    found.truncate(count);
    found
}

/// An attempt's key: the first 32 hex digits of sha-256 of `"local-proof:" + token`. The caller's token is never kept.
pub fn key_of(token: &str) -> String {
    digest(&format!("local-proof:{token}"), 32)
}

fn hexes(text: &str, count: usize) -> bool {
    text.len() == count
        && text
            .bytes()
            .all(|each| each.is_ascii_digit() || (b'a'..=b'f').contains(&each))
}

fn text_of<'a>(map: &'a Map, name: &str) -> Option<&'a str> {
    match map.get(name) {
        Some(Value::Str(text)) => text.as_str(),
        _ => None,
    }
}

fn number_of(map: &Map, name: &str) -> Option<f64> {
    let found = match map.get(name) {
        Some(Value::Float(number)) => *number,
        Some(Value::Int(number)) => number.as_i64()? as f64,
        _ => return None,
    };
    found.is_finite().then_some(found)
}

fn count_of(map: &Map, name: &str) -> Option<i64> {
    match map.get(name) {
        Some(Value::Int(number)) => number.as_i64().filter(|count| *count >= 0),
        _ => None,
    }
}

/// An engine as the file may hold it: a version line, short, no control character.
pub fn engine_text(text: &str) -> bool {
    !text.is_empty() && text.chars().count() <= 200 && !text.chars().any(char::is_control)
}

impl Record {
    fn new(route: Route, engine: &str) -> Record {
        Record {
            route,
            engine: engine.to_owned(),
            verified: 0,
            contradicted: 0,
            unknown: 0,
            streak: 0,
            last: None,
            last_at: None,
        }
    }

    fn read(value: &Value) -> Option<Record> {
        let Value::Object(map) = value else {
            return None;
        };
        let last = match map.get("last") {
            None | Some(Value::Null) => None,
            Some(Value::Str(text)) => Some(Outcome::parse(text.as_str()?)?),
            _ => return None,
        };
        let last_at = match map.get("last_at") {
            None | Some(Value::Null) => None,
            Some(_) => Some(number_of(map, "last_at")?),
        };
        let record = Record {
            route: Route::parse(text_of(map, "route")?)?,
            engine: text_of(map, "engine")
                .filter(|engine| engine_text(engine))?
                .to_owned(),
            verified: count_of(map, "verified")?,
            contradicted: count_of(map, "contradicted")?,
            unknown: count_of(map, "unknown")?,
            streak: count_of(map, "streak")?,
            last,
            last_at,
        };
        // A streak longer than the verified outcomes it counts is no record this module wrote.
        (record.streak <= record.verified).then_some(record)
    }

    fn value(&self) -> Value {
        let mut map = Map::new();
        map.insert("route".into(), Value::from(self.route.as_str()));
        map.insert("engine".into(), Value::from(self.engine.as_str()));
        map.insert("verified".into(), Value::from(self.verified));
        map.insert("contradicted".into(), Value::from(self.contradicted));
        map.insert("unknown".into(), Value::from(self.unknown));
        map.insert("streak".into(), Value::from(self.streak));
        map.insert(
            "last".into(),
            self.last
                .map_or(Value::Null, |outcome| Value::from(outcome.as_str())),
        );
        map.insert(
            "last_at".into(),
            self.last_at.map_or(Value::Null, Value::Float),
        );
        Value::Object(map)
    }

    /// One more outcome (VOID: nothing).
    fn count(&mut self, outcome: Outcome, now: f64) {
        match outcome {
            Outcome::Verified => {
                self.verified += 1;
                self.streak += 1;
            }
            Outcome::Contradicted => {
                self.contradicted += 1;
                self.streak = 0;
            }
            Outcome::Unknown => {
                self.unknown += 1;
                self.streak = 0;
            }
            Outcome::Void => return,
        }
        self.last = Some(outcome);
        self.last_at = Some(now);
    }
}

impl Attempt {
    fn read(value: &Value) -> Option<Attempt> {
        let Value::Object(map) = value else {
            return None;
        };
        Some(Attempt {
            key: text_of(map, "key").filter(|key| hexes(key, 32))?.to_owned(),
            route: Route::parse(text_of(map, "route")?)?,
            engine: text_of(map, "engine")
                .filter(|engine| engine_text(engine))?
                .to_owned(),
            at: number_of(map, "at")?,
        })
    }

    fn value(&self) -> Value {
        let mut map = Map::new();
        map.insert("key".into(), Value::from(self.key.as_str()));
        map.insert("route".into(), Value::from(self.route.as_str()));
        map.insert("engine".into(), Value::from(self.engine.as_str()));
        map.insert("at".into(), Value::Float(self.at));
        Value::Object(map)
    }
}

impl Proofs {
    /// The file's form, or None where it is damaged in any way: the wrong format, a list that is no list, any record or
    /// attempt out of shape, a (route, engine) twice, a key twice.
    pub fn parse(value: &Value) -> Option<Proofs> {
        let Value::Object(map) = value else {
            return None;
        };
        if text_of(map, "format") != Some(FORMAT) {
            return None;
        }
        let (Some(Value::Array(records)), Some(Value::Array(pending))) =
            (map.get("records"), map.get("pending"))
        else {
            return None;
        };
        let records: Vec<Record> = records
            .iter()
            .map(Record::read)
            .collect::<Option<Vec<Record>>>()?;
        let pending: Vec<Attempt> = pending
            .iter()
            .map(Attempt::read)
            .collect::<Option<Vec<Attempt>>>()?;
        for (at, record) in records.iter().enumerate() {
            if records[..at]
                .iter()
                .any(|seen| seen.route == record.route && seen.engine == record.engine)
            {
                return None;
            }
        }
        for (at, attempt) in pending.iter().enumerate() {
            if pending[..at].iter().any(|seen| seen.key == attempt.key) {
                return None;
            }
        }
        if pending.len() > IN_FLIGHT_LIMIT {
            return None;
        }
        let mut proofs = Proofs { records, pending };
        proofs.cap();
        Some(proofs)
    }

    /// The file's form.
    pub fn value(&self) -> Value {
        let mut map = Map::new();
        map.insert("format".into(), Value::from(FORMAT));
        map.insert(
            "records".into(),
            Value::Array(self.records.iter().map(Record::value).collect()),
        );
        map.insert(
            "pending".into(),
            Value::Array(self.pending.iter().map(Attempt::value).collect()),
        );
        Value::Object(map)
    }

    /// The engines in the order they last moved, the newest last.
    fn engines(&self) -> Vec<&str> {
        let mut engines: Vec<&str> = Vec::new();
        for record in &self.records {
            engines.retain(|each| *each != record.engine);
            engines.push(&record.engine);
        }
        engines
    }

    /// At most [`ENGINES_LIMIT`] engines: the one moved longest ago goes whole (every route of it closes). Attempts in
    /// flight are never dropped here. Seat rcnow: a [`Gate::Tried`] route reads a dropped record as UNTRIED - wide again -
    /// so an engine holding one NARROWED (a contradiction or an unknown since its last verified outcome) is kept while any
    /// other engine can go; only where every engine holds one does the oldest go anyway (it may then be tried once more,
    /// verified as before).
    fn cap(&mut self) {
        loop {
            let engines = self.engines();
            if engines.len() <= ENGINES_LIMIT {
                return;
            }
            let narrowed = |engine: &str| {
                self.records.iter().any(|record| {
                    record.engine == engine
                        && record.route.def().gate == Gate::Tried
                        && record.last.is_some()
                        && record.streak == 0
                })
            };
            let gone = engines
                .iter()
                .find(|engine| !narrowed(engine))
                .unwrap_or(&engines[0])
                .to_string();
            self.records.retain(|record| record.engine != gone);
        }
    }

    /// The record of `route` on `engine`.
    pub fn record(&self, route: Route, engine: &str) -> Option<&Record> {
        self.records
            .iter()
            .find(|record| record.route == route && record.engine == engine)
    }

    /// One more outcome for `route` on `engine`, the record moved last; false for VOID (nothing changed).
    fn count(&mut self, route: Route, engine: &str, outcome: Outcome, now: f64) -> bool {
        if outcome == Outcome::Void {
            return false;
        }
        let mut record = match self
            .records
            .iter()
            .position(|record| record.route == route && record.engine == engine)
        {
            Some(at) => self.records.remove(at),
            None => Record::new(route, engine),
        };
        record.count(outcome, now);
        self.records.push(record);
        self.cap();
        true
    }

    /// Attempts older than [`ENTRY_LIFE_SECONDS`] end UNKNOWN (a clock that moved back keeps them: their life runs again
    /// from the new clock's view). True where any ended.
    fn expire(&mut self, now: f64) -> bool {
        let (old, kept): (Vec<Attempt>, Vec<Attempt>) = std::mem::take(&mut self.pending)
            .into_iter()
            .partition(|attempt| now - attempt.at >= ENTRY_LIFE_SECONDS);
        self.pending = kept;
        let ended = !old.is_empty();
        for attempt in old {
            self.count(attempt.route, &attempt.engine, Outcome::Unknown, now);
        }
        ended
    }

    /// Every attempt an earlier process left (its outcome never written) ends UNKNOWN. True where any did.
    fn orphans(&mut self, now: f64) -> bool {
        let left = std::mem::take(&mut self.pending);
        let ended = !left.is_empty();
        for attempt in left {
            self.count(attempt.route, &attempt.engine, Outcome::Unknown, now);
        }
        ended
    }
}

// ------------------------------------------------------------------------------------------------- the maintainer's rules

/// How the measurement that narrows a route stands for the engine in force, as the narrowing reads it (Q-B).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Standing {
    /// A PASS made on the engine in force: v0.6.26's wide route.
    Pass,
    /// A FAIL made on the engine in force, or a FAIL where the engine in force cannot be told: narrow, always.
    FailHere,
    /// A FAIL made on another engine: v0.6.26 narrowed on it; under Q-B it is unsettled.
    FailElsewhere,
    /// No record, a PASS made elsewhere, a blocked one: unsettled.
    Unsettled,
}

impl Standing {
    pub const fn as_str(self) -> &'static str {
        match self {
            Standing::Pass => "pass",
            Standing::FailHere => "fail_here",
            Standing::FailElsewhere => "fail_elsewhere",
            Standing::Unsettled => "unsettled",
        }
    }

    /// What v0.6.26's `arming.verdict` answers for the same table and engine ("pass", "fail" or None).
    pub fn tag_verdict(self) -> Option<&'static str> {
        match self {
            Standing::Pass => Some("pass"),
            Standing::FailHere | Standing::FailElsewhere => Some("fail"),
            Standing::Unsettled => None,
        }
    }
}

/// The C1 helper (NARROW-TRY-DESIGN section 3): how `measurement` stands for `engine` in `table` (the build's table with
/// the data in force laid over it, as `Edges::table_for` gives it). The automatic check is not read: v0.6.26's narrowing
/// (`arming.verdict`) never reads it, so reading it here would narrow where the tag does not.
pub fn standing(measurement: Measurement, engine: Option<&str>, table: &Table) -> Standing {
    let Some((verdict, measured_on)) = table.get(&measurement) else {
        return Standing::Unsettled;
    };
    match (verdict, engine) {
        (Verdict::Fail, Some(engine)) if engine != measured_on => Standing::FailElsewhere,
        (Verdict::Fail, _) => Standing::FailHere,
        (Verdict::Pass, Some(engine)) if engine == measured_on => Standing::Pass,
        _ => Standing::Unsettled,
    }
}

/// Why a route is wide or narrow.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Because {
    /// A PASS on the engine in force (v0.6.26's).
    Measured,
    /// A FAIL on the engine in force (v0.6.26's; never overridden).
    FailedHere,
    /// The capability checks itself; no evidence needed (Q-B, Q-E).
    SelfChecked,
    /// `k` verified outcomes in a row on this engine (Q-A).
    Verified,
    /// Not yet `k` verified outcomes in a row on this engine (or none at all); for a [`Gate::Tried`] route, a
    /// contradiction or an unknown since the last verified outcome (NARROWED).
    NotYet,
    /// A [`Gate::Tried`] route with nothing recorded on this engine: its next use is the try (seat rcnow).
    Untried,
    /// The engine in force cannot be told: no evidence can be keyed to it.
    NoEngine,
    /// The file is there but cannot be read, or a write failed in this process.
    Unreadable,
}

impl Because {
    pub const fn as_str(self) -> &'static str {
        match self {
            Because::Measured => "measured",
            Because::FailedHere => "failed_here",
            Because::SelfChecked => "self_checked",
            Because::Verified => "verified_here",
            Because::NotYet => "not_yet",
            Because::Untried => "untried",
            Because::NoEngine => "no_engine",
            Because::Unreadable => "unreadable",
        }
    }
}

/// What [`decide`] answers: the wide route or the narrow one, and why.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Decision {
    pub wide: bool,
    pub because: Because,
}

/// The maintainer's rules as a pure function: whether `route` takes its wider route on `engine`, given how its measurement
/// stands there ([`standing`]), its record on that engine, and whether the evidence can be trusted at all (`readable`:
/// the file not refused, no write failed).
pub fn decide(
    route: Route,
    standing: Standing,
    engine: Option<&str>,
    record: Option<&Record>,
    readable: bool,
) -> Decision {
    let answer = |wide, because| Decision { wide, because };
    match standing {
        Standing::Pass => return answer(true, Because::Measured),
        Standing::FailHere => return answer(false, Because::FailedHere),
        Standing::FailElsewhere | Standing::Unsettled => {}
    }
    let k = match route.def().gate {
        Gate::SelfChecked => return answer(true, Because::SelfChecked),
        Gate::Evidence { k } => k,
        Gate::Tried => 1,
    };
    let Some(engine) = engine else {
        return answer(false, Because::NoEngine);
    };
    if !readable {
        return answer(false, Because::Unreadable);
    }
    match record.filter(|record| record.route == route && record.engine == engine) {
        Some(record) if record.streak >= i64::from(k) => answer(true, Because::Verified),
        // Seat rcnow: nothing ever counted on this engine - UNTRIED, the use itself is the try.
        found
            if route.def().gate == Gate::Tried
                && found.is_none_or(|record| record.last.is_none()) =>
        {
            answer(true, Because::Untried)
        }
        _ => answer(false, Because::NotYet),
    }
}

#[path = "localproof_file.rs"]
mod file;
pub use file::{MemoryFile, ProofFile, RealFile};

/// What a reader that never writes (the Dashboard's statement, Diagnostics) sees of the file: its records, or None where
/// it is there but cannot be read or is damaged. A missing file is the empty one. Attempts in flight are not judged here
/// (only the process that owns them ends them).
pub fn peek(file: &dyn ProofFile) -> Option<Proofs> {
    match file.read() {
        Some(value) => Proofs::parse(&value),
        None if file.present() => None,
        None => Some(Proofs::default()),
    }
}

/// The evidence of one installation, for the one process that writes it (the watcher): read once - the attempts an
/// earlier process left ending UNKNOWN - every change written whole at once. A file there but unreadable or damaged is
/// REFUSED (never overwritten; every evidence-gated route narrow); one failed write makes it unwritable until the process
/// restarts (the memory may be ahead of the file: nothing it opened may be trusted).
pub struct LocalProof {
    file: Box<dyn ProofFile>,
    pub(crate) held: Mutex<Option<Proofs>>,
    broken: AtomicBool,
    refused: AtomicBool,
}

impl LocalProof {
    pub fn new(file: Box<dyn ProofFile>) -> LocalProof {
        LocalProof {
            file,
            held: Mutex::new(None),
            broken: AtomicBool::new(false),
            refused: AtomicBool::new(false),
        }
    }

    /// The installation's own file.
    pub fn real(paths: &Paths) -> LocalProof {
        LocalProof::new(Box::new(RealFile {
            paths: paths.clone(),
        }))
    }

    /// The ONE store of this process for the installation's file (seat nt-c, for every NT seat's capability): made at the
    /// first ask, the same `Arc` after. Two stores over one file in one process would each take the other's attempts in
    /// flight for an earlier process's (ending them UNKNOWN at their first read) and write over each other's records.
    pub fn shared(paths: &Paths) -> std::sync::Arc<LocalProof> {
        use std::collections::HashMap;
        use std::sync::{Arc, OnceLock};
        static STORES: OnceLock<Mutex<HashMap<PathBuf, Arc<LocalProof>>>> = OnceLock::new();
        let mut stores = STORES
            .get_or_init(|| Mutex::new(HashMap::new()))
            .lock()
            .unwrap_or_else(PoisonError::into_inner);
        let path = Path::new(&paths.advanced_dir).join(FILE);
        Arc::clone(
            stores
                .entry(path)
                .or_insert_with(|| Arc::new(LocalProof::real(paths))),
        )
    }

    /// `f(proofs)` over the evidence read (once; the earlier process's attempts and the expired ones ended), and the file
    /// written when anything changed. Returns `f`'s answer and whether the change (if any) reached the file.
    fn with<R>(&self, now: f64, f: impl FnOnce(&mut Proofs) -> (R, bool)) -> (R, bool) {
        let mut held = self.held.lock().unwrap_or_else(PoisonError::into_inner);
        let mut first = false;
        let proofs = held.get_or_insert_with(|| {
            first = true;
            peek(self.file.as_ref()).unwrap_or_else(|| {
                self.refused.store(true, Ordering::SeqCst);
                Proofs::default()
            })
        });
        let mut moved = first && proofs.orphans(now);
        moved |= proofs.expire(now);
        let (answer, changed) = f(proofs);
        let written = if self.refused.load(Ordering::SeqCst) {
            !(changed || moved)
        } else if changed || moved {
            let written = self.file.write(&proofs.value());
            if !written {
                self.broken.store(true, Ordering::SeqCst);
            }
            written
        } else {
            true
        };
        (answer, written)
    }

    /// Whether the evidence can be trusted: the file not refused as unreadable, no write failed in this process (asked
    /// after a read: [`LocalProof::proofs`] first, or any other call).
    pub fn readable(&self) -> bool {
        !self.broken.load(Ordering::SeqCst) && !self.refused.load(Ordering::SeqCst)
    }

    /// Every record and attempt, as held now.
    pub fn proofs(&self, now: f64) -> Proofs {
        self.with(now, |proofs| (proofs.clone(), false)).0
    }

    /// The record of `route` on `engine`.
    pub fn record(&self, route: Route, engine: &str, now: f64) -> Option<Record> {
        self.with(now, |proofs| (proofs.record(route, engine).cloned(), false))
            .0
    }

    /// The maintainer's rules over the store ([`decide`]): whether `route` takes its wider route on `engine` now.
    pub fn decide(
        &self,
        route: Route,
        standing: Standing,
        engine: Option<&str>,
        now: f64,
    ) -> Decision {
        if matches!(standing, Standing::Pass | Standing::FailHere)
            || route.def().gate == Gate::SelfChecked
        {
            // Nothing to read: the file is not consulted (a PASS is v0.6.26's; a FAIL here is never overridden).
            return decide(route, standing, engine, None, true);
        }
        let record = engine.and_then(|engine| self.record(route, engine, now));
        decide(route, standing, engine, record.as_ref(), self.readable())
    }

    /// An outcome seen on `route` on `engine` that awaited nothing (a reading, a look). False where it could not be kept
    /// (refused, a write failed, the engine not a version line); VOID keeps nothing and answers true.
    pub fn record_outcome(&self, route: Route, engine: &str, outcome: Outcome, now: f64) -> bool {
        if !engine_text(engine) {
            return false;
        }
        self.with(now, |proofs| {
            ((), proofs.count(route, engine, outcome, now))
        })
        .1
    }

    /// An attempt on `route` on `engine` begun, its outcome awaited, written BEFORE the caller acts: false where it
    /// could not be written (refused, a write failed, [`IN_FLIGHT_LIMIT`] attempts already in flight, the token's key in
    /// flight already, the engine not a version line) - the caller then takes the narrow route. `token` is the caller's
    /// (an interruption id, a rule id); only its digest is kept.
    pub fn begin(&self, token: &str, route: Route, engine: &str, now: f64) -> bool {
        if !engine_text(engine) || !self.readable() {
            return false;
        }
        let key = key_of(token);
        let (began, written) = self.with(now, |proofs| {
            // Read first (the file may be refused at this very read): nothing is held for a file never written.
            if self.refused.load(Ordering::SeqCst)
                || proofs.pending.len() >= IN_FLIGHT_LIMIT
                || proofs.pending.iter().any(|attempt| attempt.key == key)
            {
                return (false, false);
            }
            proofs.pending.push(Attempt {
                key,
                route,
                engine: engine.to_owned(),
                at: now,
            });
            (true, true)
        });
        began && written && self.readable()
    }

    /// The attempt `token` began came to `outcome` (VOID: nothing counted); the attempt dropped. False where no such
    /// attempt is in flight or the change could not be written.
    pub fn settle(&self, token: &str, outcome: Outcome, now: f64) -> bool {
        let key = key_of(token);
        let (found, written) = self.with(now, |proofs| {
            let Some(at) = proofs.pending.iter().position(|attempt| attempt.key == key) else {
                return (false, false);
            };
            let attempt = proofs.pending.remove(at);
            proofs.count(attempt.route, &attempt.engine, outcome, now);
            (true, true)
        });
        found && written
    }

    /// How many attempts are in flight.
    pub fn in_flight(&self, now: f64) -> usize {
        self.with(now, |proofs| (proofs.pending.len(), false)).0
    }
}

// ------------------------------------------------------------------------------------------------- the statement field

/// Whether [`statement_field`] has anything to show for `capability` on `engine`, asked before anything else is read: a
/// capability with a route here, and the evidence unreadable or holding a record of one of its routes on `engine`.
pub fn shows(capability: &str, engine: Option<&str>, proofs: Option<&Proofs>) -> bool {
    let routes = Route::of(capability);
    if routes.is_empty() {
        return false;
    }
    let Some(proofs) = proofs else {
        return true;
    };
    engine.is_some_and(|engine| {
        routes
            .iter()
            .any(|route| proofs.record(*route, engine).is_some())
    })
}

/// The statement's `local` field for `capability` (NARROW-TRY-DESIGN section 3: "a `local` block per capability under
/// the check line"): None where the capability has no route here, or the evidence holds no record of any of its routes on
/// `engine` and is readable - so a statement where nothing was ever seen is v0.6.26's, key for key. Otherwise
/// `{"engine", "readable", "routes": [{"route", "measurement", "standing", "wide", "because", "needed", "verified",
/// "contradicted", "unknown", "streak", "last", "last_at"}]}`. `proofs` None: the file is there but unreadable.
/// Content-free: an engine's version, route names, counts, words and a time.
pub fn statement_field(
    capability: &str,
    engine: Option<&str>,
    table: &Table,
    proofs: Option<&Proofs>,
) -> Option<Value> {
    if !shows(capability, engine, proofs) {
        return None;
    }
    let routes = Route::of(capability);
    let readable = proofs.is_some();
    let record_of = |route: Route| {
        engine.and_then(|engine| proofs.and_then(|proofs| proofs.record(route, engine)))
    };
    let shown: Vec<Value> = routes
        .iter()
        .map(|route| {
            let def = route.def();
            let standing = standing(def.measurement, engine, table);
            let record = record_of(*route);
            let decision = decide(*route, standing, engine, record, readable);
            let needed = match def.gate {
                Gate::Evidence { k } => int(i64::from(k)),
                Gate::Tried => int(1),
                Gate::SelfChecked => Value::Null,
            };
            let count = |pick: fn(&Record) -> i64| int(record.map_or(0, pick));
            object([
                ("route", text(def.name)),
                ("measurement", text(def.measurement.as_str())),
                ("standing", text(standing.as_str())),
                ("wide", Value::Bool(decision.wide)),
                ("because", text(decision.because.as_str())),
                ("needed", needed),
                ("verified", count(|record| record.verified)),
                ("contradicted", count(|record| record.contradicted)),
                ("unknown", count(|record| record.unknown)),
                ("streak", count(|record| record.streak)),
                (
                    "last",
                    maybe_text(record.and_then(|record| record.last.map(Outcome::as_str))),
                ),
                (
                    "last_at",
                    record
                        .and_then(|record| record.last_at)
                        .map_or(Value::Null, Value::Float),
                ),
            ])
        })
        .collect();
    Some(object([
        ("engine", maybe_text(engine)),
        ("readable", Value::Bool(readable)),
        ("routes", Value::Array(shown)),
    ]))
}

#[cfg(test)]
#[path = "localproof_tests.rs"]
mod tests;
