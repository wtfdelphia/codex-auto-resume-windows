//! car-engine: the part that decides - what to recover, when, and what became of it (`engine/`, PLAN 1.2 row 10,
//! seat S4.1).
//!
//! The reference is one class, `Engine`, composed of nineteen mixins (`engine/__init__.py`). Here it is one struct,
//! [`Engine`], and one `impl Engine` block per mixin, in a module named as the mixin's file:
//!
//! | Python | here |
//! |---|---|
//! | `options.py` | [`options`]: what it was given, and the policy it was last told |
//! | `detect.py` | [`detect`]: turning what Codex recorded into records this product owns |
//! | `freshness.py` | [`freshness`]: whether Codex is in a state worth reading |
//! | `dispatch.py`, `delivery.py` | [`dispatch`], [`delivery`]: sending one continuation, how it is carried |
//! | `routes.py`, `tosession.py`, `foropen.py` | [`routes`], [`tosession`], [`foropen`]: P16's answers |
//! | `kinds.py`, `compaction.py` | [`kinds`], [`compaction`]: P18/P19, and a full context window's compaction |
//! | `reconcile.py` | car-scheduler ([`host`] gives it the engine) |
//! | `outcome.py`, `announce.py` | [`outcome`], [`announce`] |
//! | `guard.py`, `relaxed.py`, `resend.py` | [`guard`], [`relaxed`], [`resend`] |
//! | `plugrecords.py`, `notices.py`, `storeview.py` | [`plugrecords`], [`notices`], [`storeview`] |
//! | `impossible.py` | [`impossible`] (pure: the watcher's judge) |
//! | `launches.py`, `recordchannel.py` | [`launches`] (P12's pool), [`recordchannel`] (P2's marker-free channel) |
//!
//! What the engine is handed is [`seam`]'s: its store, its reader, its backend (S3.3's seam) and the watcher's
//! questions. The plug is car-policy's [`Guarded`]; the standard edition's is `Guarded::null()`.
//!
//! The port rule: the implementation is replaced, not the behaviour. A record is the store's `dict` (car-machine's
//! [`Map`]), read and written with Python's operators ([`py`]); an error is the class of the exception the reference
//! would raise, caught exactly where it catches one.

pub mod announce;
pub mod caught;
pub mod compaction;
pub mod delivery;
pub mod detect;
pub mod dispatch;
pub mod foropen;
pub mod freshness;
pub mod guard;
pub mod host;
pub mod impossible;
pub mod kinds;
pub mod launches;
pub mod measurement;
pub mod notices;
pub mod options;
pub mod outcome;
pub mod plugrecords;
pub mod py;
pub mod recordchannel;
pub mod relaxed;
pub mod relaygoals;
pub mod resend;
pub mod routes;
pub mod seam;
pub mod storeview;
pub mod tosession;

use std::collections::{BTreeSet, HashMap, HashSet};
use std::sync::{Arc, Mutex};

use car_machine::json::{Map, Value};
use car_machine::pyval::Py;
use car_machine::vocab_gen::domain_skips::RECOVERY_OFF;
use car_machine::vocab_gen::domain_states::WAITING;
use car_policy::classify::clock::LocalClock;
use car_policy::plug::{Alternative, Answer, Guarded, Point};
use car_policy::settings::managed::Managed;
use car_policy::settings::os::Os;

pub use options::{
    BACKOFF_LADDER, DELIVERY_TIMEOUT, Options, TRANSIENT_BACKOFF, backoff_delay, transient_delay,
};
pub use seam::{Backend, Claim, LaunchGuard, OnceWords, Register, Row, Source, Store};

/// `UNSENT` (engine/reconcile.py): the states a record may be sent from.
pub const UNSENT: &[&str] = WAITING;

/// `log(thread_id, event, detail)`.
pub type Log = Box<dyn FnMut(Option<&str>, &str, &Value)>;
/// `notify(event, payload)`: a failure is the notifier's, and is logged.
pub type Notify = Box<dyn FnMut(&str, &Map) -> Py<()>>;
/// `os.environ.get(name)`.
pub type Environ = Box<dyn Fn(&str) -> Option<String>>;

/// What the engine is given beside its store, reader and backend (`Engine(..., *, keyword=...)`), each defaulting as
/// the reference's keyword does.
pub struct Given {
    pub dispatch_lock: Option<Arc<Mutex<()>>>,
    pub clock: Box<dyn Fn() -> f64>,
    pub log: Option<Log>,
    pub options: Map,
    pub notify: Option<Notify>,
    pub language: Option<String>,
    pub home_lock: Option<Box<dyn Fn() -> Py<bool>>>,
    pub engine_state: Option<Box<dyn Fn() -> Py<Value>>>,
    pub plug: Arc<Guarded>,
    pub connectivity: Option<Box<dyn Fn() -> Py<Value>>>,
    pub home_key: String,
    /// `open_store`: whether a worker could open a store of its own; the opener itself is handed with
    /// `Engine::set_opener` (P12's pool, engine/launches.rs).
    pub open_store: bool,
    pub once_words: Option<Box<dyn OnceWords>>,
    /// The draw jitter asks (`random.Random().random()`), only while jitter is on.
    pub draw: Box<dyn FnMut() -> f64>,
    /// What `time.localtime`/`time.mktime` read: quiet hours and a reset's time in a continuation.
    pub local: Box<dyn LocalClock>,
    /// `os.environ.get` and Windows' preferred UI languages, as a continuation's language is resolved.
    pub environ: Environ,
    pub windows_languages: Box<dyn Fn() -> Vec<String>>,
    /// What the settings' coercion reads of the machine.
    pub os: Arc<dyn Os + Send + Sync>,
}

/// The part that decides.
pub struct Engine {
    pub store: Box<dyn Store>,
    pub source: Box<dyn Source>,
    pub backend: Box<dyn Backend>,
    pub plug: Arc<Guarded>,
    pub dispatch_lock: Option<Arc<Mutex<()>>>,
    pub clock: Box<dyn Fn() -> f64>,
    pub log_sink: Log,
    pub notify_sink: Notify,
    pub language: String,
    pub home_lock: Box<dyn Fn() -> Py<bool>>,
    pub engine_state: Box<dyn Fn() -> Py<Value>>,
    pub connectivity: Box<dyn Fn() -> Py<Value>>,
    /// v0.6.15-beta: the Codex home this engine recovers in - '' for the default - and whether that home was taken out
    /// of Settings, after which it only watches what it sent until that settles.
    pub home_key: String,
    pub retiring: bool,
    pub open_store: bool,
    pub once_words: Option<Box<dyn OnceWords>>,
    pub policy_values: Map,
    pub managed: Managed,
    pub options: Options,
    /// v0.6.26: whether this tick's detection could read Codex's history (None: it did not try).
    pub detection_failed: Option<bool>,
    /// v0.6.26 (review V6): what each record the plug handed over this tick waits for, by conversation.
    pub handed_waits: Map,
    /// A test seam (S4.2's scenario proxy, seat proxy5j2; the product sets none): `presend_problem` as a test replaced
    /// it on the engine (`engine.presend_problem = lambda claim: ...`), asked in car-engine's own last look's place at
    /// the two sends that make it (dispatch's and the route's).
    pub presend_problem_replaced: Option<PresendProblem>,
    pub(crate) draw_source: Box<dyn FnMut() -> f64>,
    pub(crate) local: Box<dyn LocalClock>,
    pub(crate) environ: Environ,
    pub(crate) windows_languages: Box<dyn Fn() -> Vec<String>>,
    pub(crate) os: Arc<dyn Os + Send + Sync>,
    pub(crate) more_quiet: Vec<Value>,
    pub(crate) usage_cache: Option<(f64, Value)>,
    pub(crate) told: HashSet<String>,
    pub(crate) declined: HashSet<String>,
    pub(crate) skips_told: py::Kept<(String, String)>,
    pub(crate) passed_known: py::Kept<String>,
    pub(crate) seen_failed: Option<Value>,
    /// A test seam (S4.2's scenario proxy, seat proxy5f2; the product sets none): the reference's private
    /// `_record_problem(record, app)` as a test replaced it on the engine (`engine._record_problem = broken`),
    /// asked in car-engine's own last look's place before the one send of a record of the plug's.
    pub record_problem_replaced: Option<RecordProblem>,
    pub(crate) off_told: bool,
    /// Relay mode (`engine/relaygoals.py` `_relay_goal_asked`): when each conversation's goal was last asked to be
    /// set active, forgotten all at once past `relaygoals::GOALS_REMEMBERED`.
    pub(crate) relay_goal_asked: std::collections::HashMap<String, f64>,
    /// Relay mode (`_relay_goal_tries`): each conversation's last pause tried - its goal, marker and count.
    pub(crate) relay_goal_tries: std::collections::HashMap<String, relaygoals::Tried>,
    /// Relay mode (`_relay_goal_ours`): the goal relay mode set active and read back, by conversation, for the hold.
    pub(crate) relay_goal_ours: std::collections::HashMap<String, String>,
    /// Relay mode (`_relay_goal_held`): since when each conversation's standard continuation has been held.
    pub(crate) relay_goal_held: std::collections::HashMap<String, f64>,
    pub(crate) passed_since: Option<f64>,
    pub(crate) unadmitted: HashMap<String, f64>,
    /// v0.6.27 beta (seat nu-a, NU6): the failures with an unknown error tag already looked at and not corroborated
    /// as a usage limit - each looked at once, so neither its rollout nor the live usage is read again for it.
    pub(crate) uncorroborated: HashSet<String>,
    pub(crate) early_look: Option<String>,
    pub(crate) early_at: Option<f64>,
    pub(crate) schedule_said: Option<Answer<Alternative>>,
    pub(crate) announced: HashSet<String>,
    pub(crate) stale_since: HashMap<String, f64>,
    pub(crate) stale_seen: HashMap<String, f64>,
    pub(crate) watching_since: f64,
    pub(crate) stale_cleared_at: f64,
    pub(crate) no_trace: indexed::Indexed,
    pub(crate) seen_queued: HashSet<String>,
    pub(crate) seen_queued_cleared_at: f64,
    pub(crate) resent_looked_at: Option<f64>,
    pub(crate) loaded_cache: HashMap<String, (f64, Value)>,
    pub(crate) watch_offset: u64,
    pub(crate) once_sent: HashMap<String, Value>,
    pub(crate) once_seen: HashMap<String, Value>,
    pub(crate) once_doubted: HashSet<String>,
    pub(crate) session_holders: HashMap<String, Value>,
    pub(crate) session_kinds: Option<BTreeSet<String>>,
    pub(crate) widened: Option<BTreeSet<String>>,
    pub(crate) loaded_since: HashMap<String, f64>,
    pub(crate) for_open_seen: HashMap<String, f64>,
    pub(crate) wrap_ups: HashMap<String, BTreeSet<String>>,
    /// `_records_flying`: the plug's records watched in flight, by id, in the order first seen.
    pub(crate) records_flying: Map,
    /// `_back_refused`: the plug's records Codex would not give back out of its queue.
    pub(crate) back_refused: HashSet<String>,
    /// `_records_noted`: the plug's records whose would-send line was written.
    pub(crate) records_noted: HashSet<String>,
    /// P12: what opens a store for a worker (`open_store`), the pool open for this tick, the worker taken for the send
    /// being dispatched, and whether that send goes to it (`_pool`, `_held_slot`, `_pooling`).
    pub(crate) opener: Option<launches::Opener>,
    pub(crate) pool: Option<launches::LaunchPool<Row>>,
    pub(crate) held_slot: Option<launches::Slot>,
    pub(crate) pooling: bool,
}

/// The soak probe's look (seat soakmem, feature `soak-probe`): how many entries each of the engine's own collections
/// holds, by the field's name.
#[cfg(feature = "soak-probe")]
impl Engine {
    pub fn probe_sizes(&self) -> Vec<(&'static str, usize)> {
        vec![
            ("handed_waits", self.handed_waits.len()),
            ("more_quiet", self.more_quiet.len()),
            ("told", self.told.len()),
            ("declined", self.declined.len()),
            ("skips_told", self.skips_told.len()),
            ("passed_known", self.passed_known.len()),
            ("unadmitted", self.unadmitted.len()),
            ("announced", self.announced.len()),
            ("stale_since", self.stale_since.len()),
            ("stale_seen", self.stale_seen.len()),
            ("no_trace", self.no_trace.0.len()),
            ("seen_queued", self.seen_queued.len()),
            ("loaded_cache", self.loaded_cache.len()),
            ("once_sent", self.once_sent.len()),
            ("once_seen", self.once_seen.len()),
            ("once_doubted", self.once_doubted.len()),
            ("session_holders", self.session_holders.len()),
            ("loaded_since", self.loaded_since.len()),
            ("for_open_seen", self.for_open_seen.len()),
            ("wrap_ups", self.wrap_ups.len()),
            ("records_flying", self.records_flying.len()),
            ("back_refused", self.back_refused.len()),
            ("records_noted", self.records_noted.len()),
            ("policy_values", self.policy_values.len()),
        ]
    }
}

/// The uncertain submissions a look found no trace of, in the order found (`_no_trace`, a `dict`).
pub(crate) mod indexed {
    #[derive(Debug, Default)]
    pub struct Indexed(pub Vec<(String, f64)>);

    impl Indexed {
        pub fn pop(&mut self, key: &str) {
            self.0.retain(|(each, _)| each != key);
        }
        pub fn insert(&mut self, key: &str, at: f64) {
            match self.0.iter_mut().find(|(each, _)| each == key) {
                Some(slot) => slot.1 = at,
                None => self.0.push((key.to_owned(), at)),
            }
        }
    }
}

impl Engine {
    /// `Engine(store, source, backend, **given)`.
    pub fn new(
        store: Box<dyn Store>,
        source: Box<dyn Source>,
        backend: Box<dyn Backend>,
        given: Given,
    ) -> Engine {
        let clock = given.clock;
        let watching_since = clock();
        let mut options = Options::default();
        options.apply(&given.options);
        // D15: a panic inside a seam is the exception the reference meets at that call (caught.rs).
        Engine {
            store: Box::new(caught::Caught(store)),
            source: Box::new(caught::Caught(source)),
            backend: Box::new(caught::Caught(backend)),
            plug: given.plug,
            dispatch_lock: given.dispatch_lock,
            clock,
            log_sink: given.log.unwrap_or_else(|| Box::new(|_, _, _| {})),
            notify_sink: given.notify.unwrap_or_else(|| Box::new(|_, _| Ok(()))),
            language: given.language.unwrap_or_else(|| "en".into()),
            home_lock: given.home_lock.unwrap_or_else(|| Box::new(|| Ok(true))),
            engine_state: given
                .engine_state
                .unwrap_or_else(|| Box::new(|| Ok(Value::from("verified")))),
            connectivity: given
                .connectivity
                .unwrap_or_else(|| Box::new(|| Ok(Value::Null))),
            home_key: given.home_key,
            retiring: false,
            open_store: given.open_store,
            once_words: given
                .once_words
                .map(|words| Box::new(caught::Caught(words)) as Box<dyn OnceWords>),
            policy_values: car_policy::settings::defaults(),
            managed: Managed::default(),
            options,
            detection_failed: None,
            handed_waits: Map::new(),
            presend_problem_replaced: None,
            draw_source: given.draw,
            local: given.local,
            environ: given.environ,
            windows_languages: given.windows_languages,
            os: given.os,
            more_quiet: Vec::new(),
            usage_cache: None,
            told: HashSet::new(),
            declined: HashSet::new(),
            skips_told: py::Kept::new(),
            passed_known: py::Kept::new(),
            seen_failed: None,
            off_told: false,
            relay_goal_asked: std::collections::HashMap::new(),
            relay_goal_tries: std::collections::HashMap::new(),
            relay_goal_ours: std::collections::HashMap::new(),
            relay_goal_held: std::collections::HashMap::new(),
            passed_since: None,
            unadmitted: HashMap::new(),
            uncorroborated: HashSet::new(),
            early_look: None,
            early_at: None,
            schedule_said: None,
            announced: HashSet::new(),
            stale_since: HashMap::new(),
            stale_seen: HashMap::new(),
            watching_since,
            stale_cleared_at: f64::NEG_INFINITY,
            no_trace: indexed::Indexed::default(),
            seen_queued: HashSet::new(),
            seen_queued_cleared_at: f64::NEG_INFINITY,
            resent_looked_at: None,
            loaded_cache: HashMap::new(),
            watch_offset: 0,
            once_sent: HashMap::new(),
            once_seen: HashMap::new(),
            once_doubted: HashSet::new(),
            session_holders: HashMap::new(),
            session_kinds: None,
            widened: None,
            loaded_since: HashMap::new(),
            for_open_seen: HashMap::new(),
            wrap_ups: HashMap::new(),
            records_flying: Map::new(),
            back_refused: HashSet::new(),
            records_noted: HashSet::new(),
            opener: None,
            pool: None,
            held_slot: None,
            pooling: false,
            record_problem_replaced: None,
        }
    }

    /// `self.clock()`.
    pub fn now(&self) -> f64 {
        (self.clock)()
    }

    /// `self.log(thread_id, event, detail)`.
    pub fn log(&mut self, thread_id: Option<&str>, event: &str, detail: Value) {
        (self.log_sink)(thread_id, event, &detail);
    }

    // ------------------------------------------------------------------ tick
    /// `tick()`: one pass of the loop. v0.6.19 (issue #50): a person's usage check is served at this tick's looks or
    /// said not checked at its end.
    pub fn tick(&mut self) -> Py<()> {
        let now = self.now();
        let before = self.store.usage_checks_asked(now).unwrap_or_default();
        // `try: self._tick() finally: self._usage_checks_left(before)`: run however the tick ends, a panic included,
        // which then goes on to the caller as the exception would.
        let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| self.tick_once()));
        self.usage_checks_left(&before);
        match result {
            Ok(result) => result,
            Err(panic) => std::panic::resume_unwind(panic),
        }
    }

    fn tick_once(&mut self) -> Py<()> {
        self.detection_failed = None;
        self.handed_waits = Map::new();
        // The watch and outcome observation continue when recovery is paused: taking back a queued continuation is
        // exactly what a Pause asks for.
        if self.observe_projections().is_err() {
            self.log(None, "projection_check_unavailable", Value::Null);
        }
        car_scheduler::watch::watch(self)?;
        self.observe_all()?;
        self.watch_resent()?; // v0.6.14: a resend found twice; nothing for the standard edition
        self.prune_once_words(); // v0.6.16-beta.3
        // v0.6.15-beta: a Codex home taken out of Settings only watches what it sent until that settles.
        if self.retiring {
            return Ok(());
        }
        // v0.6.11: an administrator's DisableAutoResume is a Pause here too.
        let settings = self.store.settings()?;
        if !py::truthy(py::get(&settings, "enabled")) || self.managed.disable_auto_resume {
            if !self.off_told {
                self.off_told = true;
                self.log(None, RECOVERY_OFF, Value::Null);
            }
            self.paused_records();
            self.paused_residents();
            return Ok(());
        }
        self.off_told = false;
        // P19 and P18: which conversations detection takes up from here on (engine/kinds.py).
        self.session_kinds()?;
        // The view is made, its moment read from the clock, where the reference makes it.
        let now = self.now();
        let errand = {
            let view = self.view(now);
            self.plug.tick(&view)
        };
        let result = self.tick_recover(now);
        if let Answer::Is(errand) = errand {
            self.errand(errand, now);
        }
        result
    }

    /// `StoreView(self.store, now, self.last_usage, home_key=self.home_key)`.
    pub(crate) fn view(&self, now: f64) -> storeview::StoreView<'_> {
        storeview::StoreView::new(self.store.as_ref(), now, self.last_usage(), &self.home_key)
    }

    fn tick_recover(&mut self, now: f64) -> Py<()> {
        if self.collect().is_err() {
            self.detection_failed = Some(true);
            self.log(None, "detection_unavailable_no_submission", Value::Null);
            return Ok(());
        }
        self.detection_failed = Some(false);
        let due = self.records(UNSENT)?;
        // P12: how many sends may wait for their receipts at once - 1, one after another in this thread, unless the
        // plug answers 2 to 8. Every claim and look stays here; a worker only waits for a receipt, and every one is
        // joined and settled before the tick goes on (engine/launches.rs).
        let workers = self.workers(&due);
        if workers > 1
            && let Some(opener) = &self.opener
        {
            let started = std::time::Instant::now();
            self.pool = Some(launches::LaunchPool::new(
                usize::try_from(workers).unwrap_or(1),
                std::sync::Arc::clone(opener),
                Box::new(move || started.elapsed().as_secs_f64()),
                Box::new(|seconds| std::thread::sleep(std::time::Duration::from_secs_f64(seconds))),
            ));
        }
        for row in &due {
            if car_scheduler::caught(|| self.attempt(row)).is_err() {
                let thread = py::s(row, "thread_id");
                self.log(
                    Some(&thread),
                    "eligibility_check_failed_no_submission",
                    Value::Null,
                );
            }
        }
        if let Some(pool) = self.pool.take() {
            pool.close(&mut |current, response| self.settle_launch(&current, &response, true));
        }
        // Relay mode: a paused goal in a conversation the running app does not hold, set active again (relaygoals.rs).
        // Off, the default, nothing is read or asked.
        self.relay_goals();
        // v0.6.14: what the watch found no trace of, put to the plug for one more send (P7).
        if !self.plug.is_null() {
            self.resend_uncertain();
        }
        // P2: the records of the advanced store that are due (engine/plugrecords.py), on the tick's view.
        self.plug_records(now);
        Ok(())
    }

    /// `_paused_residents()` (P22, v0.6.22): while paused, the one question asked - only of a plug that wants it.
    fn paused_residents(&mut self) {
        if self.plug.is_null() || !self.plug.wants(Point::Resident) {
            return;
        }
        let now = self.now();
        let errand = {
            let view = self.view(now);
            self.plug.resident(&view)
        };
        if let Answer::Is(errand) = errand {
            self.errand(errand, now);
        }
    }

    /// `_errand(errand)` (P8, v0.6.14): run once, last in the tick, handed a way to ask for the store's errand guards
    /// (`store.errand_guard(held=self.errand_held)`), each of which also asks what the engine knows and the store does
    /// not (`errand_held`). One that raises - or panics (D15) - is logged from the fixed table and costs itself alone.
    fn errand(&mut self, errand: Box<dyn car_policy::plug::Errand>, now: f64) {
        let ran = {
            let engine = &*self;
            let view = engine.view(now);
            // `plughands.Errand.run`: one errand asks for at most ERRAND_GUARDS guards a tick; each one past them is
            // `nullcontext(False)` - refused, no transaction. (Each call here is one guard, entered once: `_Once`.)
            let mut asked = 0_usize;
            let mut guards = |body: &mut dyn FnMut(bool) -> Value| {
                asked += 1;
                if asked > car_policy::plug::hands::ERRAND_GUARDS {
                    return Ok(body(false));
                }
                engine
                    .store
                    .errand_guard(&mut || engine.errand_held(), body)
                    .map_err(|_| car_policy::plug::HookFailed)
            };
            std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
                errand.run(&view, &mut guards)
            }))
        };
        if !matches!(ran, Ok(Ok(_))) {
            self.log(None, "plug_errand_failed", Value::Null);
        }
    }

    /// `_records(states)`: this engine's own home's records in `states` (v0.6.15-beta): never another home's.
    pub fn records(&self, states: &[&str]) -> Py<Vec<Row>> {
        self.store.records_in(states, Some(&self.home_key))
    }

    /// `_claimed(thread_id)`: this home's records that may have put a continuation into `thread_id`.
    pub fn claimed(&self, thread_id: &str) -> Py<Vec<Row>> {
        Ok(self
            .store
            .claimed_on_thread(thread_id)?
            .into_iter()
            .filter(|row| py::text_of(row, "home_key") == Some(self.home_key.as_str()))
            .collect())
    }
}

/// `_record_problem(record, app)` as a test replaced it: (move, gate, reason) to tell, None to send, Err its raise.
pub type RecordProblem = Box<
    dyn FnMut(
        &Map,
        &Value,
    ) -> Py<Option<(car_policy::plug::RecordMove, &'static str, &'static str)>>,
>;

/// `presend_problem(claim, forced)` as a test replaced it: (target, reason, delay) to give the claim back, None to send,
/// Err its raise.
pub type PresendProblem = Box<dyn FnMut(Option<&Row>, bool) -> Py<Option<delivery::Problem>>>;
