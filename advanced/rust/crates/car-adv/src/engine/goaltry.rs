//! The Goal channel's try on an engine M2b was not made on (v0.6.27 beta, #70; GOAL-FALLBACK-DESIGN 2.3-2.4, seat GF2):
//! the tries in flight and what each came to, kept in `goaltries.json` beside `autocheck.json`.
//!
//! No reference: v0.6.26 never tries. What is here is the plug's half of the try - core holds no window and no memory of
//! its own (P23 asks, core withdraws, settles and releases as it does for `queue_for_open`):
//!
//! * `pending[]`, the working state: one entry per interruption a try was sent for, read by P23 ([`decide`], E3) and
//!   P14 (`goal.rs`'s `moved`, E5-E8), and P5's "one try per interruption" (condition 3). Dropped at its record's end or
//!   after [`ENTRY_LIFE_SECONDS`].
//! * `engines[]`, a record of results: per engine how many tries worked, did not or could not be confirmed, and the last
//!   one - for the statement, Diagnostics and the export only. Nothing reads it to decide anything (the maintainer's Q1, "try
//!   again every time"): an engine with forty "did not" is asked exactly what one with none is.
//!
//! Content-free: an entry's `key` is a digest of the interruption id, its `goal` a digest of the goal id; no conversation,
//! goal or queue id, no words, no path. The file is written whole by car-machine's writer, replaced atomically.

use std::path::{Path, PathBuf};
use std::sync::{Mutex, PoisonError};

use car_config::Paths;
use car_machine::json::{Map, Value};

/// The file's name, in the installation's advanced folder (the purge takes it with the folder's other files).
pub const FILE: &str = "goaltries.json";
/// What the file says it is.
pub const FORMAT: &str = "car-goal-tries/1";
/// How long Codex has to take the item before it is taken back (the maintainer's Q2: 150 s, not M2b's 60 s).
pub const WINDOW_SECONDS: f64 = 150.0;
/// An entry's life: core's `unknown_reconcile_window_seconds`.
pub const ENTRY_LIFE_SECONDS: f64 = 86_400.0;
/// At most this many engines' results, the oldest dropped.
pub const ENGINES_LIMIT: usize = 8;
/// At most this many tries in flight (`sent`, `taking_back`): P5 names no further try while they fill it, and the
/// interruption goes v0.6.26's ordinary way (REVIEW-gf GFR-3).
pub const IN_FLIGHT_LIMIT: usize = 16;
/// At most this many entries in all: the tries in flight and the interruptions that fell back. Past it the fallen-back
/// entries go first, oldest first; one in flight goes only when nothing else can (never, while P5 keeps to
/// [`IN_FLIGHT_LIMIT`]) - so a try in flight is always taken back, and the maintainer's Q3 (no P3 hold after a take-back)
/// holds for as many fallen-back interruptions as a whole account's limit can bring at once.
pub const PENDING_LIMIT: usize = 2 * IN_FLIGHT_LIMIT;
/// A file larger than this is read as damaged.
pub const MAX_BYTES: u64 = 65_536;

/// Where an entry stands.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Phase {
    /// Written before the goal was set; the item is (or may be) in Codex's queue.
    Sent,
    /// P23 answered NOT_CONFIRMED; core takes it back.
    TakingBack,
    /// Core released it and sends the ordinary continuation: P5 and P3 defer for this interruption.
    FellBack,
}

impl Phase {
    pub const fn as_str(self) -> &'static str {
        match self {
            Phase::Sent => "sent",
            Phase::TakingBack => "taking_back",
            Phase::FellBack => "fell_back",
        }
    }

    fn parse(text: &str) -> Option<Phase> {
        [Phase::Sent, Phase::TakingBack, Phase::FellBack]
            .into_iter()
            .find(|phase| phase.as_str() == text)
    }
}

/// Why a try is taken back (E3).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Why {
    /// The window passed (or the clock moved back) with the item still queued.
    NotTaken,
    /// The goal is another one, or no longer active.
    GoalChanged,
    /// Another Codex is in force.
    EngineChanged,
}

impl Why {
    pub const fn as_str(self) -> &'static str {
        match self {
            Why::NotTaken => "not_taken",
            Why::GoalChanged => "goal_changed",
            Why::EngineChanged => "engine_changed",
        }
    }

    fn parse(text: &str) -> Option<Why> {
        [Why::NotTaken, Why::GoalChanged, Why::EngineChanged]
            .into_iter()
            .find(|why| why.as_str() == text)
    }
}

/// What a try came to. VOID is no result: nothing is counted.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Came {
    Worked,
    DidNot,
    Unknown,
    Void,
}

impl Came {
    pub const fn as_str(self) -> &'static str {
        match self {
            Came::Worked => "worked",
            Came::DidNot => "did_not",
            Came::Unknown => "unknown",
            Came::Void => "void",
        }
    }

    fn parse(text: &str) -> Option<Came> {
        [Came::Worked, Came::DidNot, Came::Unknown]
            .into_iter()
            .find(|came| came.as_str() == text)
    }
}

/// One try in flight.
#[derive(Clone, Debug, PartialEq)]
pub struct Entry {
    pub key: String,
    pub engine: String,
    pub goal: String,
    pub at: f64,
    pub phase: Phase,
    pub why: Option<Why>,
}

/// One engine's results.
#[derive(Clone, Debug, PartialEq)]
pub struct Results {
    pub engine: String,
    pub worked: i64,
    pub did_not: i64,
    pub unknown: i64,
    pub last: Option<Came>,
    pub last_at: Option<f64>,
}

/// The whole file.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Tries {
    pub engines: Vec<Results>,
    pub pending: Vec<Entry>,
}

/// `sha256(text)` as hex, its first `count` digits.
fn digest(text: &str, count: usize) -> String {
    let mut found = car_machine::hash::hex(&car_machine::hash::sha256(text.as_bytes()));
    found.truncate(count);
    found
}

/// An entry's key: the first 32 hex digits of sha-256 of `"goal-try:" + interruption_id`.
pub fn key_of(interruption_id: &str) -> String {
    digest(&format!("goal-try:{interruption_id}"), 32)
}

/// A goal as the file holds it: the first 16 hex digits of sha-256 of its id.
pub fn goal_digest(goal_id: &str) -> String {
    digest(goal_id, 16)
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

fn engine_text(text: &str) -> bool {
    !text.is_empty() && text.chars().count() <= 200 && !text.chars().any(char::is_control)
}

impl Entry {
    fn read(value: &Value) -> Option<Entry> {
        let Value::Object(map) = value else {
            return None;
        };
        let key = text_of(map, "key").filter(|key| hexes(key, 32))?;
        let engine = text_of(map, "engine").filter(|engine| engine_text(engine))?;
        let goal = text_of(map, "goal").filter(|goal| hexes(goal, 16))?;
        let why = match map.get("why") {
            None | Some(Value::Null) => None,
            Some(Value::Str(text)) => Some(Why::parse(text.as_str()?)?),
            _ => return None,
        };
        Some(Entry {
            key: key.to_owned(),
            engine: engine.to_owned(),
            goal: goal.to_owned(),
            at: number_of(map, "at")?,
            phase: Phase::parse(text_of(map, "phase")?)?,
            why,
        })
    }

    fn value(&self) -> Value {
        let mut map = Map::new();
        map.insert("key".into(), Value::from(self.key.as_str()));
        map.insert("engine".into(), Value::from(self.engine.as_str()));
        map.insert("goal".into(), Value::from(self.goal.as_str()));
        map.insert("at".into(), Value::Float(self.at));
        map.insert("phase".into(), Value::from(self.phase.as_str()));
        map.insert(
            "why".into(),
            self.why
                .map_or(Value::Null, |why| Value::from(why.as_str())),
        );
        Value::Object(map)
    }
}

impl Results {
    fn new(engine: &str) -> Results {
        Results {
            engine: engine.to_owned(),
            worked: 0,
            did_not: 0,
            unknown: 0,
            last: None,
            last_at: None,
        }
    }

    fn read(value: &Value) -> Option<Results> {
        let Value::Object(map) = value else {
            return None;
        };
        let last = match map.get("last") {
            None | Some(Value::Null) => None,
            Some(Value::Str(text)) => Some(Came::parse(text.as_str()?)?),
            _ => return None,
        };
        let last_at = match map.get("last_at") {
            None | Some(Value::Null) => None,
            Some(_) => Some(number_of(map, "last_at")?),
        };
        Some(Results {
            engine: text_of(map, "engine")
                .filter(|engine| engine_text(engine))?
                .to_owned(),
            worked: count_of(map, "worked")?,
            did_not: count_of(map, "did_not")?,
            unknown: count_of(map, "unknown")?,
            last,
            last_at,
        })
    }

    fn value(&self) -> Value {
        let mut map = Map::new();
        map.insert("engine".into(), Value::from(self.engine.as_str()));
        map.insert("worked".into(), Value::from(self.worked));
        map.insert("did_not".into(), Value::from(self.did_not));
        map.insert("unknown".into(), Value::from(self.unknown));
        map.insert(
            "last".into(),
            self.last
                .map_or(Value::Null, |came| Value::from(came.as_str())),
        );
        map.insert(
            "last_at".into(),
            self.last_at.map_or(Value::Null, Value::Float),
        );
        Value::Object(map)
    }
}

impl Tries {
    /// The file's form read; anything damaged - the wrong format, a list that is no list, any entry or result out of
    /// shape - is the empty file (E10: P23 then defers for rows it does not know, and core's own `expired` ends them).
    pub fn read(value: &Value) -> Tries {
        Tries::parse(value).unwrap_or_default()
    }

    /// The file's form, or None where it is damaged in any way [`Tries::read`] reads as empty.
    pub fn parse(value: &Value) -> Option<Tries> {
        let Value::Object(map) = value else {
            return None;
        };
        if text_of(map, "format") != Some(FORMAT) {
            return None;
        }
        let (Some(Value::Array(engines)), Some(Value::Array(pending))) =
            (map.get("engines"), map.get("pending"))
        else {
            return None;
        };
        let engines: Option<Vec<Results>> = engines.iter().map(Results::read).collect();
        let pending: Option<Vec<Entry>> = pending.iter().map(Entry::read).collect();
        let mut tries = Tries {
            engines: engines?,
            pending: pending?,
        };
        tries.cap();
        Some(tries)
    }

    /// The file's form.
    pub fn value(&self) -> Value {
        let mut map = Map::new();
        map.insert("format".into(), Value::from(FORMAT));
        map.insert(
            "engines".into(),
            Value::Array(self.engines.iter().map(Results::value).collect()),
        );
        map.insert(
            "pending".into(),
            Value::Array(self.pending.iter().map(Entry::value).collect()),
        );
        Value::Object(map)
    }

    fn cap(&mut self) {
        let over = self.engines.len().saturating_sub(ENGINES_LIMIT);
        self.engines.drain(..over);
        while self.pending.len() > PENDING_LIMIT {
            let at = self
                .pending
                .iter()
                .position(|entry| entry.phase == Phase::FellBack)
                .unwrap_or(0);
            self.pending.remove(at);
        }
    }

    /// E9: entries older than [`ENTRY_LIFE_SECONDS`] dropped (an entry from the future is kept: P23's own check takes a
    /// clock that moved back as not taken).
    fn expire(&mut self, now: f64) -> bool {
        let before = self.pending.len();
        self.pending
            .retain(|entry| now - entry.at < ENTRY_LIFE_SECONDS);
        before != self.pending.len()
    }

    /// One more result for `engine`, the engine moved last (the oldest dropped past the cap).
    fn count(&mut self, engine: &str, came: Came, now: f64) {
        if came == Came::Void {
            return;
        }
        let mut results = match self.engines.iter().position(|each| each.engine == engine) {
            Some(at) => self.engines.remove(at),
            None => Results::new(engine),
        };
        match came {
            Came::Worked => results.worked += 1,
            Came::DidNot => results.did_not += 1,
            Came::Unknown => results.unknown += 1,
            Came::Void => {}
        }
        results.last = Some(came);
        results.last_at = Some(now);
        self.engines.push(results);
        self.cap();
    }
}

/// What the goal is now, as P23 and P14 read it: its digest and status, or None where it cannot be read.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct GoalNow {
    pub digest: String,
    pub status: String,
}

/// E3 as a pure function: what P23 answers for `entry` at `now`, given the engine and the goal in force (None: cannot be
/// told, which decides nothing). `Some(why)`: NOT_CONFIRMED; None: DEFER.
///
/// Only an entry still `sent` is judged; one already `taking_back` keeps its why (core may hold the take-back a pass
/// behind a running turn); one that fell back is the ordinary continuation's, core's own, never taken back.
pub fn decide(
    entry: &Entry,
    now: f64,
    engine: Option<&str>,
    goal: Option<&GoalNow>,
) -> Option<Why> {
    match entry.phase {
        Phase::FellBack => return None,
        Phase::TakingBack => return Some(entry.why.unwrap_or(Why::NotTaken)),
        Phase::Sent => {}
    }
    if engine.is_some_and(|engine| engine != entry.engine) {
        return Some(Why::EngineChanged);
    }
    if let Some(goal) = goal
        && (goal.digest != entry.goal
            || goal.status != crate::vocabulary::GoalStatus::Active.as_str())
    {
        return Some(Why::GoalChanged);
    }
    if now - entry.at >= WINDOW_SECONDS || now < entry.at {
        return Some(Why::NotTaken);
    }
    None
}

/// Where the file is kept: the real file in the advanced folder, or a test's memory.
pub trait TriesFile: Send + Sync {
    /// The file's value; None where there is none or it cannot be read as JSON (damaged: read as empty).
    fn read(&self) -> Option<Value>;
    /// Whether a file is there at all, readable or not (REVIEW-gf GFR-3n): one that is there but cannot be read, or is
    /// damaged, is never overwritten. A file that keeps no such distinction says no.
    fn present(&self) -> bool {
        false
    }
    /// The whole file replaced; false where it could not be written.
    fn write(&self, value: &Value) -> bool;
}

/// `config/advanced/goaltries.json`, written as `autocheck._write` writes its record: the home's folders made, the
/// advanced folder ours (no link, inside the home, the owner's marker), then car-machine's writer, replaced atomically.
pub struct RealFile {
    pub paths: Paths,
}

impl RealFile {
    fn path(&self) -> PathBuf {
        Path::new(&self.paths.advanced_dir).join(FILE)
    }
}

impl TriesFile for RealFile {
    fn read(&self) -> Option<Value> {
        let path = self.path();
        let found = std::fs::metadata(&path).ok()?;
        if found.len() > MAX_BYTES {
            return None;
        }
        let raw = car_machine::pyfile::read(&path).ok()?;
        car_machine::json::from_str(std::str::from_utf8(&raw).ok()?).ok()
    }

    fn present(&self) -> bool {
        std::fs::symlink_metadata(self.path()).is_ok()
    }

    fn write(&self, value: &Value) -> bool {
        if self.paths.ensure().is_err() {
            return false;
        }
        let folder = PathBuf::from(&self.paths.advanced_dir);
        let text = folder.to_string_lossy().into_owned();
        if car_config::paths::is_link(&text) || (folder.exists() && !self.paths.confined(&text)) {
            return false;
        }
        match std::fs::create_dir(&folder) {
            Ok(()) => {}
            Err(_) if folder.is_dir() => {}
            Err(_) => return false,
        }
        let marker = folder.join(car_config::paths::OWNER_MARKER);
        if !marker.exists()
            && std::fs::write(&marker, crate::state::session::owner_text().as_bytes()).is_err()
        {
            return false;
        }
        car_codex::compat::files::write_json_atomic(
            &self.path().to_string_lossy(),
            value,
            "goaltries",
        )
        .is_ok()
    }
}

/// A test's file: held in memory, written as JSON text and read back from it, a write refused while `refuse` is set.
#[derive(Default)]
pub struct MemoryFile {
    pub text: Mutex<Option<String>>,
    pub refuse: std::sync::atomic::AtomicBool,
    pub writes: std::sync::atomic::AtomicUsize,
}

impl TriesFile for MemoryFile {
    fn read(&self) -> Option<Value> {
        let held = self.text.lock().unwrap_or_else(PoisonError::into_inner);
        car_machine::json::from_str(held.as_deref()?).ok()
    }

    fn present(&self) -> bool {
        self.text
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .is_some()
    }

    fn write(&self, value: &Value) -> bool {
        if self.refuse.load(std::sync::atomic::Ordering::SeqCst) {
            return false;
        }
        let Ok(text) = car_machine::json::to_string(
            value,
            &car_machine::json::Options::wire()
                .separators(",", ":")
                .sort_keys(true),
        ) else {
            return false;
        };
        *self.text.lock().unwrap_or_else(PoisonError::into_inner) = Some(text);
        self.writes
            .fetch_add(1, std::sync::atomic::Ordering::SeqCst);
        true
    }
}

/// The tries `file` keeps as [`GoalTries`] reads them: the empty tries where there is no file, None where it is REFUSED -
/// there but unreadable (too large, not JSON, a folder in its place) or damaged in any way [`Tries::parse`] refuses
/// (REVIEW-gf GFR-3n). One rule for the watcher and for Diagnostics, which says a refused file (seat beta1).
pub fn load(file: &dyn TriesFile) -> Option<Tries> {
    match file.read() {
        Some(value) => Tries::parse(&value),
        None if file.present() => None,
        None => Some(Tries::default()),
    }
}

/// The tries of one installation, for one process: read once (E9), every change written whole at once. One failed write
/// and no try starts again until the watcher restarts (condition 5). A file that is there but cannot be read, or is
/// damaged, is read as empty (E10) and REFUSED: never overwritten, no try started while it stands (REVIEW-gf GFR-3n) -
/// as v0.6.26's store never resets a state file it cannot read; P5 then defers, v0.6.26's ordinary continuation.
pub struct GoalTries {
    file: Box<dyn TriesFile>,
    pub(crate) held: Mutex<Option<Tries>>,
    broken: std::sync::atomic::AtomicBool,
    refused: std::sync::atomic::AtomicBool,
}

impl GoalTries {
    pub fn new(file: Box<dyn TriesFile>) -> GoalTries {
        GoalTries {
            file,
            held: Mutex::new(None),
            broken: std::sync::atomic::AtomicBool::new(false),
            refused: std::sync::atomic::AtomicBool::new(false),
        }
    }

    /// The installation's own file.
    pub fn real(paths: &Paths) -> GoalTries {
        GoalTries::new(Box::new(RealFile {
            paths: paths.clone(),
        }))
    }

    /// `f(tries)` over the tries read (once, the expired entries dropped), and the file written when `f` says it changed
    /// them. A write that fails marks the tries unwritable; `f`'s answer is still given.
    fn with<R>(&self, now: f64, f: impl FnOnce(&mut Tries) -> (R, bool)) -> (R, bool) {
        let mut held = self.held.lock().unwrap_or_else(PoisonError::into_inner);
        let tries = held.get_or_insert_with(|| {
            load(self.file.as_ref()).unwrap_or_else(|| {
                self.refused
                    .store(true, std::sync::atomic::Ordering::SeqCst);
                Tries::default()
            })
        });
        let expired = tries.expire(now);
        let (answer, changed) = f(tries);
        let mut written = true;
        if self.refused.load(std::sync::atomic::Ordering::SeqCst) {
            written = !(changed || expired);
        } else if changed || expired {
            written = self.file.write(&tries.value());
            if !written {
                self.broken.store(true, std::sync::atomic::Ordering::SeqCst);
            }
        }
        (answer, written)
    }

    /// Condition 5: no write has failed in this process, and the file is not one refused as unreadable (asked after a
    /// read: [`GoalTries::in_flight`] first).
    pub fn writable(&self) -> bool {
        !self.broken.load(std::sync::atomic::Ordering::SeqCst)
            && !self.refused.load(std::sync::atomic::Ordering::SeqCst)
    }

    /// The entry for `key`, if one is in flight (or fell back).
    pub fn entry(&self, key: &str, now: f64) -> Option<Entry> {
        self.with(now, |tries| {
            (
                tries.pending.iter().find(|each| each.key == key).cloned(),
                false,
            )
        })
        .0
    }

    /// How many tries are in flight (`sent` or `taking_back`).
    pub fn in_flight(&self, now: f64) -> usize {
        self.with(now, |tries| {
            (
                tries
                    .pending
                    .iter()
                    .filter(|entry| entry.phase != Phase::FellBack)
                    .count(),
                false,
            )
        })
        .0
    }

    /// E2: the entry written before anything is asked of Codex; false where it could not be written.
    pub fn begin(&self, key: &str, engine: &str, goal: &str, at: f64) -> bool {
        let entry = Entry {
            key: key.to_owned(),
            engine: engine.to_owned(),
            goal: goal.to_owned(),
            at,
            phase: Phase::Sent,
            why: None,
        };
        self.with(at, |tries| {
            tries.pending.retain(|each| each.key != key);
            tries.pending.push(entry);
            tries.cap();
            ((), true)
        })
        .1
    }

    /// E3's NOT_CONFIRMED: the entry is taking back, and why (kept as the first why given).
    pub fn taking_back(&self, key: &str, why: Why, now: f64) {
        self.with(now, |tries| {
            let Some(entry) = tries.pending.iter_mut().find(|each| each.key == key) else {
                return ((), false);
            };
            if entry.phase == Phase::TakingBack {
                return ((), false);
            }
            entry.phase = Phase::TakingBack;
            entry.why = Some(why);
            ((), true)
        });
    }

    /// The try for `key` ended as `came` (VOID: no result), the entry dropped - or, where it fell back, kept as FELL_BACK
    /// so P5 and P3 defer for the interruption.
    pub fn ended(&self, key: &str, came: Came, fell_back: bool, now: f64) {
        self.with(now, |tries| {
            let Some(at) = tries.pending.iter().position(|each| each.key == key) else {
                return ((), false);
            };
            let engine = tries.pending[at].engine.clone();
            if fell_back {
                tries.pending[at].phase = Phase::FellBack;
            } else {
                tries.pending.remove(at);
            }
            tries.count(&engine, came, now);
            ((), true)
        });
    }

    /// The entry for `key` dropped, nothing counted (its record ended after it fell back).
    pub fn drop_entry(&self, key: &str, now: f64) {
        self.with(now, |tries| {
            let before = tries.pending.len();
            tries.pending.retain(|each| each.key != key);
            ((), before != tries.pending.len())
        });
    }

    /// The results, as the statement and Diagnostics show them (GF3's).
    pub fn results(&self, now: f64) -> Vec<Results> {
        self.with(now, |tries| (tries.engines.clone(), false)).0
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const T0: f64 = 1_788_628_000.0;
    const ENGINE: &str = "codex-cli 0.168.0-alpha.2";

    fn memory() -> GoalTries {
        GoalTries::new(Box::new(MemoryFile::default()))
    }

    fn entry(phase: Phase) -> Entry {
        Entry {
            key: key_of("i-1"),
            engine: ENGINE.into(),
            goal: goal_digest("goal-1"),
            at: T0,
            phase,
            why: None,
        }
    }

    fn active(goal: &str) -> GoalNow {
        GoalNow {
            digest: goal_digest(goal),
            status: "active".into(),
        }
    }

    #[test]
    fn keys_and_digests_are_short_hex_and_never_the_ids() {
        let key = key_of("4b1f3c1e-0000-7000-8000-000000000001");
        assert!(hexes(&key, 32));
        assert!(hexes(&goal_digest("goal-1"), 16));
        assert_ne!(key_of("a"), key_of("b"));
        assert_eq!(key_of("abc"), digest("goal-try:abc", 64)[..32].to_owned());
    }

    #[test]
    fn e3_decides_over_every_input() {
        let sent = entry(Phase::Sent);
        let goal = active("goal-1");
        // Inside the window, the same engine and goal: DEFER.
        for at in [0.0, 1.0, 60.0, 149.0, 149.999] {
            assert_eq!(
                decide(&sent, T0 + at, Some(ENGINE), Some(&goal)),
                None,
                "{at}"
            );
        }
        // The window's edge: at 150 s, NOT_CONFIRMED (>=, never >).
        for at in [150.0, 150.001, 300.0, 86_399.0] {
            assert_eq!(
                decide(&sent, T0 + at, Some(ENGINE), Some(&goal)),
                Some(Why::NotTaken),
                "{at}"
            );
        }
        // The clock moved back.
        assert_eq!(
            decide(&sent, T0 - 0.001, Some(ENGINE), Some(&goal)),
            Some(Why::NotTaken)
        );
        // Another engine first, then the goal.
        assert_eq!(
            decide(&sent, T0 + 1.0, Some("codex-cli 0.169.0"), Some(&goal)),
            Some(Why::EngineChanged)
        );
        assert_eq!(
            decide(&sent, T0 + 1.0, Some(ENGINE), Some(&active("goal-2"))),
            Some(Why::GoalChanged)
        );
        for status in ["complete", "paused", "usage_limited", "cleared", ""] {
            let ended = GoalNow {
                digest: goal_digest("goal-1"),
                status: status.into(),
            };
            assert_eq!(
                decide(&sent, T0 + 1.0, Some(ENGINE), Some(&ended)),
                Some(Why::GoalChanged),
                "{status}"
            );
        }
        // What cannot be told decides nothing; the window still runs.
        assert_eq!(decide(&sent, T0 + 1.0, None, None), None);
        assert_eq!(decide(&sent, T0 + 150.0, None, None), Some(Why::NotTaken));
        // A taking-back entry keeps its why; one that fell back is never judged.
        let mut back = entry(Phase::TakingBack);
        back.why = Some(Why::GoalChanged);
        assert_eq!(
            decide(&back, T0 + 1.0, Some(ENGINE), Some(&goal)),
            Some(Why::GoalChanged)
        );
        assert_eq!(
            decide(&entry(Phase::FellBack), T0 + 999.0, Some("x"), None),
            None
        );
    }

    #[test]
    fn the_file_round_trips_and_holds_no_id() {
        let tries = memory();
        assert!(tries.begin(&key_of("i-1"), ENGINE, &goal_digest("goal-1"), T0));
        tries.taking_back(&key_of("i-1"), Why::NotTaken, T0 + 150.0);
        tries.ended(&key_of("i-1"), Came::DidNot, true, T0 + 450.0);
        let value = tries.file.read().unwrap();
        let read = Tries::read(&value);
        assert_eq!(read.pending.len(), 1);
        assert_eq!(read.pending[0].phase, Phase::FellBack);
        assert_eq!(read.pending[0].why, Some(Why::NotTaken));
        assert_eq!(read.engines[0].did_not, 1);
        assert_eq!(read.engines[0].last, Some(Came::DidNot));
        assert_eq!(read.engines[0].last_at, Some(T0 + 450.0));
        assert_eq!(Tries::read(&read.value()), read);
        let text =
            car_machine::json::to_string(&value, &car_machine::json::Options::wire()).unwrap();
        assert!(!text.contains("i-1") && !text.contains("goal-1"), "{text}");
        assert!(text.contains(FORMAT));
    }

    #[test]
    fn caps_keep_eight_engines_and_drop_fallen_back_entries_before_any_in_flight() {
        let tries = memory();
        for index in 0..20 {
            let key = key_of(&format!("i-{index}"));
            assert!(tries.begin(
                &key,
                &format!("engine {index}"),
                &goal_digest("g"),
                T0 + index as f64
            ));
        }
        assert_eq!(tries.in_flight(T0), 20);
        for index in 0..20 {
            tries.ended(
                &key_of(&format!("i-{index}")),
                Came::Worked,
                false,
                T0 + 100.0,
            );
        }
        let read = Tries::read(&tries.file.read().unwrap());
        assert_eq!(read.engines.len(), ENGINES_LIMIT);
        assert!(read.pending.is_empty());
        // Every entry was kept and counted; the newest 8 engines stay.
        let engines: Vec<&str> = read
            .engines
            .iter()
            .map(|each| each.engine.as_str())
            .collect();
        assert_eq!(engines.first(), Some(&"engine 12"));
        assert_eq!(engines.last(), Some(&"engine 19"));
        // Past the cap with nothing fallen back, the oldest goes (P5 never lets it get there: IN_FLIGHT_LIMIT).
        let tries = memory();
        for index in 0..(PENDING_LIMIT + 4) {
            tries.begin(
                &key_of(&format!("i-{index}")),
                ENGINE,
                &goal_digest("g"),
                T0,
            );
        }
        assert_eq!(
            Tries::read(&tries.file.read().unwrap()).pending.len(),
            PENDING_LIMIT
        );
        assert!(tries.entry(&key_of("i-3"), T0).is_none());
        assert!(tries.entry(&key_of("i-4"), T0).is_some());
        // With entries fallen back, they go first - the newest one too - and no try in flight is dropped.
        let tries = memory();
        tries.begin(&key_of("fb-old"), ENGINE, &goal_digest("g"), T0);
        tries.ended(&key_of("fb-old"), Came::DidNot, true, T0);
        for index in 0..(PENDING_LIMIT - 2) {
            tries.begin(
                &key_of(&format!("i-{index}")),
                ENGINE,
                &goal_digest("g"),
                T0,
            );
        }
        tries.begin(&key_of("fb-new"), ENGINE, &goal_digest("g"), T0);
        tries.ended(&key_of("fb-new"), Came::DidNot, true, T0);
        assert_eq!(tries.in_flight(T0), PENDING_LIMIT - 2);
        tries.begin(&key_of("one more"), ENGINE, &goal_digest("g"), T0);
        tries.begin(&key_of("and one"), ENGINE, &goal_digest("g"), T0);
        assert!(tries.entry(&key_of("fb-old"), T0).is_none());
        assert!(tries.entry(&key_of("fb-new"), T0).is_none());
        assert!(tries.entry(&key_of("i-0"), T0).is_some());
        assert_eq!(tries.in_flight(T0), PENDING_LIMIT);
    }

    #[test]
    fn entries_past_a_day_are_dropped_when_read() {
        let tries = memory();
        tries.begin(&key_of("old"), ENGINE, &goal_digest("g"), T0);
        tries.begin(&key_of("new"), ENGINE, &goal_digest("g"), T0 + 1_000.0);
        assert!(
            tries
                .entry(&key_of("old"), T0 + ENTRY_LIFE_SECONDS - 1.0)
                .is_some()
        );
        assert!(
            tries
                .entry(&key_of("old"), T0 + ENTRY_LIFE_SECONDS)
                .is_none()
        );
        assert!(
            tries
                .entry(&key_of("new"), T0 + ENTRY_LIFE_SECONDS)
                .is_some()
        );
        assert_eq!(Tries::read(&tries.file.read().unwrap()).pending.len(), 1);
    }

    #[test]
    fn damaged_forms_read_as_empty() {
        let good = {
            let tries = memory();
            tries.begin(&key_of("i"), ENGINE, &goal_digest("g"), T0);
            tries.ended(&key_of("i"), Came::Unknown, false, T0);
            tries.begin(&key_of("j"), ENGINE, &goal_digest("g"), T0);
            tries.file.read().unwrap()
        };
        assert_eq!(Tries::read(&good).pending.len(), 1);
        let damaged = [
            "null",
            "[]",
            "{}",
            r#"{"format": "car-goal-tries/2", "engines": [], "pending": []}"#,
            r#"{"format": "car-goal-tries/1", "engines": {}, "pending": []}"#,
            r#"{"format": "car-goal-tries/1", "engines": [], "pending": [{"key": "x"}]}"#,
            r#"{"format": "car-goal-tries/1", "engines": [{"engine": "e", "worked": -1, "did_not": 0, "unknown": 0}], "pending": []}"#,
            r#"{"format": "car-goal-tries/1", "engines": [{"engine": "e", "worked": 1.5, "did_not": 0, "unknown": 0}], "pending": []}"#,
            r#"{"format": "car-goal-tries/1", "engines": [], "pending": [{"key": "0123456789abcdef0123456789abcdef", "engine": "e", "goal": "0123456789abcdef", "at": 1, "phase": "gone", "why": null}]}"#,
            r#"{"format": "car-goal-tries/1", "engines": [], "pending": [{"key": "0123456789ABCDEF0123456789abcdef", "engine": "e", "goal": "0123456789abcdef", "at": 1, "phase": "sent", "why": null}]}"#,
            r#"{"format": "car-goal-tries/1", "engines": [], "pending": [{"key": "0123456789abcdef0123456789abcdef", "engine": "e", "goal": "0123456789abcdef", "at": true, "phase": "sent", "why": null}]}"#,
        ];
        for text in damaged {
            let value = car_machine::json::from_str(text).unwrap();
            assert_eq!(Tries::read(&value), Tries::default(), "{text}");
        }
        // Text that is no JSON at all: the memory file reads None, the tries are empty.
        let file = MemoryFile::default();
        *file.text.lock().unwrap() = Some("{not json".into());
        let tries = GoalTries::new(Box::new(file));
        assert!(tries.entry(&key_of("i"), T0).is_none());
        assert!(tries.results(T0).is_empty());
    }

    #[test]
    fn one_failed_write_makes_it_unwritable_until_restart() {
        let file = MemoryFile::default();
        file.refuse.store(true, std::sync::atomic::Ordering::SeqCst);
        let tries = GoalTries::new(Box::new(file));
        assert!(tries.writable());
        assert!(!tries.begin(&key_of("i"), ENGINE, &goal_digest("g"), T0));
        assert!(!tries.writable());
    }

    #[test]
    fn results_count_every_engine_apart_and_void_counts_nothing() {
        let tries = memory();
        for (index, came) in [
            Came::Worked,
            Came::DidNot,
            Came::DidNot,
            Came::Unknown,
            Came::Void,
        ]
        .into_iter()
        .enumerate()
        {
            let key = key_of(&format!("i-{index}"));
            tries.begin(&key, ENGINE, &goal_digest("g"), T0);
            tries.ended(&key, came, false, T0 + index as f64);
        }
        let results = tries.results(T0 + 10.0);
        assert_eq!(results.len(), 1);
        assert_eq!(
            (results[0].worked, results[0].did_not, results[0].unknown),
            (1, 2, 1)
        );
        assert_eq!(results[0].last, Some(Came::Unknown));
        assert_eq!(results[0].last_at, Some(T0 + 3.0));
    }

    #[test]
    fn the_real_file_is_written_in_the_advanced_folder_and_read_back() {
        let scratch = std::env::temp_dir().join(format!(
            "car-gf2-goaltries-{}-{}",
            std::process::id(),
            line!()
        ));
        let _ = std::fs::remove_dir_all(&scratch);
        std::fs::create_dir_all(&scratch).unwrap();
        let home = scratch.to_string_lossy().into_owned();
        let paths = Paths::new(
            Some(&home),
            &home,
            &|_| None,
            car_config::Os::here(false, std::sync::Arc::new(NoLinks)),
        )
        .unwrap();
        let tries = GoalTries::real(&paths);
        assert!(tries.begin(&key_of("i"), ENGINE, &goal_digest("g"), T0));
        let written = Path::new(&paths.advanced_dir).join(FILE);
        assert!(written.is_file());
        let again = GoalTries::real(&paths);
        assert_eq!(
            again.entry(&key_of("i"), T0).map(|e| e.phase),
            Some(Phase::Sent)
        );
        std::fs::write(&written, b"\xff\xfe damaged").unwrap();
        let damaged = GoalTries::real(&paths);
        assert!(damaged.entry(&key_of("i"), T0).is_none());
        // Refused, never overwritten (REVIEW-gf GFR-3n).
        assert!(!damaged.writable());
        assert!(!damaged.begin(&key_of("j"), ENGINE, &goal_digest("g"), T0));
        assert_eq!(std::fs::read(&written).unwrap(), b"\xff\xfe damaged");
        // A missing file is the empty one, written at the first try.
        std::fs::remove_file(&written).unwrap();
        let fresh = GoalTries::real(&paths);
        assert!(fresh.begin(&key_of("k"), ENGINE, &goal_digest("g"), T0));
        assert!(fresh.writable());
        let _ = std::fs::remove_dir_all(&scratch);
    }

    #[derive(Debug)]
    struct NoLinks;

    impl car_config::Links for NoLinks {
        fn is_symlink(&self, _path: &Path) -> bool {
            false
        }
    }
}
