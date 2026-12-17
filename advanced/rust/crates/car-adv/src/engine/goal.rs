//! `goal_continuation`'s code (seat S7.2e1b; `engine/goal.py`): a conversation's goal Codex paused at a usage limit set
//! active again - at P16 (a route, while the running app does not hold it), P3 (thread_available's hold while the goal
//! carries it on; known_failure's VERIFIED_RESET) and P5 (a channel, where M2b passed for the Codex in force).
//!
//! What it never does: create a goal, touch its words, or decide - every gate, the claim, the pre-send look and the
//! launch guard are core's. Core holds the launch guard around the whole route or send here (car-policy's `Route` and
//! `Channel` take none), so the reference's "consent refused" answer never arises from core (AUDIT-v0628.md); a guard a
//! caller hands in ([`GoalHands::resume_in`], [`GoalHands::send_in`]: a test seam) is entered as the reference's is.
//!
//! Its seams ([`GoalWorld`]): the app-server session (`session=`), the goals reader (`home=`: a goal that cannot be read
//! is no goal), M2b's verdict for the Codex in force (`view=`, `measured=`), and the clock.
//!
//! v0.6.27 beta (#70, seat GF2; GOAL-FALLBACK-DESIGN 2): where M2b was never made on the Codex in force (no verdict, or a
//! PASS on another Codex), P5 TRIES the channel while the app holds the conversation - the goal set active and the
//! continuation queued exactly as v0.6.26 does it, an entry in `goaltries.json` written first ([`super::goaltry`]) -
//! and P23 (`verify`) has core take it back where Codex did not take it within 150 s, or the goal or the engine changed;
//! core then releases it and sends the ordinary continuation (P5 and P3 defer for that interruption). P14 (`moved`)
//! records what each try came to. A PASS on this very Codex is v0.6.26's channel, a FAIL made on it (or the automatic
//! check's GONE) v0.6.26's DEFER - and from beta.2 (seat nt-c, Q-B) a FAIL made only on another Codex is tried; nothing a try records ever changes what the next interruption is asked (the maintainer's Q1). The
//! world's three beta seams - `held`, `engine`, `tries` - each answer "cannot tell" in a world that has none, and then
//! nothing is tried: what every v0.6.26 diff's world gives.

use std::collections::BTreeMap;
use std::sync::{Arc, Mutex, PoisonError};

use car_config::Paths;
use car_machine::domain::ids;
use car_machine::json::{Map, Str, Value};
use car_machine::vocab_gen::domain_states::TERMINAL;
use car_policy::classify::failures::reset_verified_value;
use car_policy::classify::vocab_gen::failures;
use car_policy::plug::{Alternative, Channel, Route};

use super::goaltry::{Came, GoalNow, GoalTries, Phase, Why, decide, goal_digest, key_of};
use super::markerfree::{
    LaunchGuard, Open, Opened, no_session, not_started, opened_in, prompt_passes, queue_id,
    text_input,
};
use crate::capabilities::{Code, Raised, Said, Spoke};
use crate::codex::session::SessionError;
use crate::vocabulary::GoalStatus;

pub const CAPABILITY: &str = "goal_continuation";
pub const SET: &str = "thread/goal/set";
pub const ADD: &str = "thread/queue/add";
/// How long the standard continuation is held back while a conversation's goal is active, from the first time the app
/// was found holding it so.
pub const HOLD_SECONDS: f64 = 600.0;
/// Records remembered for that, forgotten all at once past this many.
pub const SEEN_LIMIT: usize = 4096;
/// Where core asks P16 for a conversation the running app does not hold (core's engine/delivery.APP_FREE).
pub const APP_FREE: &str = "app_free";

/// A conversation's goal as this reads it: its id and its status word.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct GoalSeen {
    pub goal_id: String,
    pub status: String,
}

/// `Goals(home).read(thread_id)`, every failure None (`_goal`: a goal that cannot be read is no goal).
pub type GoalLook = Arc<dyn Fn(&Value) -> Option<GoalSeen> + Send + Sync>;

/// How M2b stands for the Codex in force, as P5 reads it (GOAL-FALLBACK-DESIGN 2.1).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum M2bWord {
    /// A PASS made on this very Codex: v0.6.26's channel.
    Pass,
    /// A FAIL made on the Codex in force, or the automatic check's GONE for M2b's calls: DEFER, as v0.6.26.
    Fail,
    /// No verdict, a PASS on another Codex (the automatic check never stands in), or - v0.6.27 beta.2, Q-B - a FAIL made
    /// only on another Codex: a try, where 2.2 holds.
    Unsettled,
    /// The Codex in force, the view or the table cannot be told: DEFER.
    Unknown,
}

impl M2bWord {
    /// v0.6.26's `_m2b()` as a word: a pass, or nothing to tell a FAIL from no verdict by (no try is made of it).
    pub fn of_pass(passed: bool) -> M2bWord {
        if passed {
            M2bWord::Pass
        } else {
            M2bWord::Unknown
        }
    }
}

/// `settled(M2B, version, table, checked)` as P5's word: the version unknown is Unknown; HERE a pass; FAILED and GONE a
/// fail; STANDS_IN and UNSETTLED unsettled - a try is never made a PASS by the automatic check.
///
/// v0.6.27 beta.2 (seat nt-c; DECISIONS.md "The seven narrowed capabilities", Q-B "and M2b"): a FAIL made on ANOTHER
/// Codex no longer narrows the try on the one in force - it reads as unsettled (`localproof::standing`'s
/// `FailElsewhere`), unless the automatic check found M2b's calls GONE on the one in force. A FAIL made on the Codex in
/// force stays a fail, as v0.6.26 and GF2 had it.
pub fn m2b_word(
    version: Option<&str>,
    table: &crate::measured::Table,
    checked: &crate::autocheck::Results,
) -> M2bWord {
    use crate::autocheck::Settled;
    use crate::vocabulary::{AutoResult, Measurement};
    if version.is_none() {
        return M2bWord::Unknown;
    }
    match crate::autocheck::settled(Measurement::M2b, version, table, checked) {
        Settled::Here => M2bWord::Pass,
        Settled::Failed
            if super::localproof::standing(Measurement::M2b, version, table)
                == super::localproof::Standing::FailElsewhere
                && checked.get(&Measurement::M2b) != Some(&AutoResult::Fail) =>
        {
            M2bWord::Unsettled
        }
        Settled::Failed | Settled::Gone => M2bWord::Fail,
        Settled::StandsIn | Settled::Unsettled => M2bWord::Unsettled,
    }
}

/// `app_holds(paths, thread)`: whether the running app holds a conversation now; None where that cannot be told.
pub type HeldLook = Arc<dyn Fn(&Value) -> Option<bool> + Send + Sync>;

/// The seams the code is made with.
#[derive(Clone)]
pub struct GoalWorld {
    pub open: Open,
    pub goal: GoalLook,
    /// `_m2b()`: how M2b stands for the Codex in force (any failure: Unknown).
    pub m2b: Arc<dyn Fn() -> M2bWord + Send + Sync>,
    pub clock: Arc<dyn Fn() -> f64 + Send + Sync>,
    /// `app_holds(paths, thread)`: True where the running app holds the conversation now, None where that cannot be
    /// told (no try).
    pub held: HeldLook,
    /// The Codex in force as the view names it, None where it cannot be told (no try).
    pub engine: Arc<dyn Fn() -> Option<String> + Send + Sync>,
    /// The tries and their file; None in a world that keeps none (no try).
    pub tries: Option<Arc<GoalTries>>,
}

impl GoalWorld {
    /// What `make(paths)` gives: no session, no goals (no Codex home known here), no M2b, the system clock, and nothing
    /// to try with.
    pub fn bare() -> GoalWorld {
        GoalWorld {
            open: no_session(),
            goal: Arc::new(|_| None),
            m2b: Arc::new(|| M2bWord::Unknown),
            clock: Arc::new(crate::state::session::wall_clock),
            held: Arc::new(|_| None),
            engine: Arc::new(|| None),
            tries: None,
        }
    }
}

/// A try P5 named (E1): the interruption's key and the Codex it is tried on. Nothing is written until the send.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Try {
    pub key: String,
    pub engine: String,
}

/// `m2b_passed(view, measured)`: a pass on the very version the Compatibility Registry's view names. `entry` is
/// `measured.get(Measurement.M2B)` as (verdict, version), where it is a pair.
pub fn m2b_passed(version: Option<&str>, entry: Option<(&str, &str)>) -> bool {
    matches!((version, entry), (Some(version), Some((verdict, on))) if verdict == "pass" && on == version)
}

fn word(text: &str) -> Value {
    Value::Str(text.into())
}

fn field<'a>(record: &'a Value, name: &str) -> &'a Value {
    static NULL: Value = Value::Null;
    match record {
        Value::Object(map) => map.get(name).unwrap_or(&NULL),
        _ => &NULL,
    }
}

fn is(value: &Value, text: &str) -> bool {
    matches!(value, Value::Str(held) if held.as_str() == Some(text))
}

/// `_usage_record(record)`: a usage limit of a conversation with a canonical id.
fn usage_record(record: &Value) -> bool {
    matches!(record, Value::Object(_))
        && is(field(record, "category"), failures::USAGE_LIMIT)
        && ids::is_uuid(field(record, "thread_id"))
}

fn answer(pairs: &[(&str, Value)]) -> Value {
    let mut map = Map::new();
    for (name, value) in pairs {
        map.insert((*name).into(), value.clone());
    }
    Value::Object(map)
}

fn unknown(error: &SessionError) -> Value {
    answer(&[
        ("outcome", word("unknown")),
        (
            "error_code",
            word(if error.text() == "protocol_timeout" {
                "queue_timeout"
            } else {
                "queue_result_unknown"
            }),
        ),
    ])
}

fn result_unknown() -> Value {
    answer(&[
        ("outcome", word("unknown")),
        ("error_code", word("queue_result_unknown")),
    ])
}

fn set_params(thread_id: &str) -> Value {
    answer(&[
        ("threadId", word(thread_id)),
        ("status", word(GoalStatus::Active.as_str())),
    ])
}

/// What the route and the channel do (`resume`, `send`), over the code's seams.
#[derive(Clone)]
pub struct GoalHands {
    pub(crate) world: GoalWorld,
}

impl GoalHands {
    fn goal(&self, thread: &Value) -> Option<GoalSeen> {
        (self.world.goal)(thread)
    }

    /// `_limited(record)`: the goal of `record`'s conversation where it is paused by the usage limit.
    fn limited(&self, record: &Value) -> Option<GoalSeen> {
        if !usage_record(record) {
            return None;
        }
        self.goal(field(record, "thread_id"))
            .filter(|goal| goal.status == GoalStatus::UsageLimited.as_str())
    }

    /// `_opened(launch_guard, first)`: a session entered (and `first` written with its opening), or what core is told
    /// (nothing was asked of Codex) - markerfree's [`opened_in`].
    fn opened(&self, guard: Option<&mut dyn LaunchGuard>, first: Option<(&str, Value)>) -> Opened {
        opened_in(&self.world.open, CAPABILITY, guard, first)
    }

    /// `resume(thread_id, still_unloaded=...)`: the paused goal set active again; never raises.
    pub fn resume(&self, thread_id: &str, still_unloaded: Option<&dyn Fn() -> bool>) -> Value {
        self.resume_in(thread_id, still_unloaded, None)
    }

    /// [`GoalHands::resume`] with a launch guard handed in (a test seam, markerfree's [`LaunchGuard`]).
    pub fn resume_in(
        &self,
        thread_id: &str,
        still_unloaded: Option<&dyn Fn() -> bool>,
        guard: Option<&mut dyn LaunchGuard>,
    ) -> Value {
        let thread = word(thread_id);
        if !ids::is_uuid(&thread) {
            return not_started("queue_preflight_failed");
        }
        let Some(before) = self
            .goal(&thread)
            .filter(|goal| goal.status == GoalStatus::UsageLimited.as_str())
        else {
            return not_started("queue_preflight_failed");
        };
        let mut channel = match self.opened(guard, None) {
            Ok((channel, _)) => channel,
            Err(told) => return told,
        };
        let yes = |look: Option<&dyn Fn() -> bool>| look.is_none_or(|look| look());
        if !yes(still_unloaded) {
            channel.exit();
            return not_started("queue_preflight_failed");
        }
        match channel.call(SET, Some(set_params(thread_id))) {
            Ok(_) => {}
            Err(SessionError::Refused) => {
                channel.exit();
                return not_started("queue_preflight_failed");
            }
            Err(error) => {
                if error.method() == Some(SET) {
                    let after = self.goal(&thread);
                    if after.is_none_or(|after| after.status != GoalStatus::Active.as_str()) {
                        channel.exit();
                        return not_started("queue_preflight_failed");
                    }
                }
                channel.exit();
                return unknown(&error);
            }
        }
        channel.exit();
        let after = self.goal(&thread);
        if after.is_none_or(|after| {
            after.goal_id != before.goal_id || after.status != GoalStatus::Active.as_str()
        }) {
            return result_unknown();
        }
        if !yes(still_unloaded) {
            return result_unknown();
        }
        answer(&[("outcome", word("accepted")), ("queue_id", Value::Null)])
    }

    /// `send(thread_id, prompt, client_id=None)`: the goal set active, then the words added to the queue; never
    /// raises. With a try (E2), its entry is written once the goal is read and before anything is asked of Codex - a
    /// write that fails is not_started - and an answer of not_started drops it (VOID).
    pub fn send(
        &self,
        thread_id: &str,
        prompt: &Str,
        client_id: Option<&str>,
        attempt: Option<&Try>,
    ) -> Value {
        self.send_in(thread_id, prompt, client_id, None, attempt)
    }

    /// [`GoalHands::send`] with a launch guard handed in (a test seam, markerfree's [`LaunchGuard`]): the set written
    /// inside it, with the session's start. A try's entry is written before the guard is entered (a JSON file, never
    /// advanced.sqlite: fix72).
    pub fn send_in(
        &self,
        thread_id: &str,
        prompt: &Str,
        client_id: Option<&str>,
        guard: Option<&mut dyn LaunchGuard>,
        attempt: Option<&Try>,
    ) -> Value {
        let told = self.sent(thread_id, prompt, client_id, guard, attempt);
        if let (Some(attempt), Some(tries)) = (attempt, &self.world.tries)
            && is(field(&told, "outcome"), "not_started")
        {
            tries.ended(&attempt.key, Came::Void, false, (self.world.clock)());
        }
        told
    }

    fn sent(
        &self,
        thread_id: &str,
        prompt: &Str,
        client_id: Option<&str>,
        guard: Option<&mut dyn LaunchGuard>,
        attempt: Option<&Try>,
    ) -> Value {
        let thread = word(thread_id);
        if !ids::is_uuid(&thread)
            || !prompt_passes(prompt)
            || !client_id.is_none_or(|client| ids::is_uuid(&word(client)))
        {
            return not_started("queue_preflight_failed");
        }
        let client = client_id.map_or_else(car_platform::ipc_pipe::uuid4, str::to_owned);
        let params = answer(&[
            ("threadId", thread.clone()),
            ("input", text_input(prompt)),
            ("clientUserMessageId", word(&client)),
        ]);
        let Some(before) = self
            .goal(&thread)
            .filter(|goal| goal.status == GoalStatus::UsageLimited.as_str())
        else {
            return not_started("queue_preflight_failed");
        };
        if let Some(attempt) = attempt {
            let written = self.world.tries.as_ref().is_some_and(|tries| {
                tries.begin(
                    &attempt.key,
                    &attempt.engine,
                    &goal_digest(&before.goal_id),
                    (self.world.clock)(),
                )
            });
            if !written {
                return not_started("queue_preflight_failed");
            }
        }
        let (mut channel, pending) = match self.opened(guard, Some((SET, set_params(thread_id)))) {
            Ok(opened) => opened,
            Err(told) => return told,
        };
        let written = match pending {
            Some(pending) => pending.answer(channel.as_mut()),
            None => Err(SessionError::Refused),
        };
        let told = match written {
            Err(SessionError::Refused) => Some(not_started("queue_preflight_failed")),
            Err(error) => {
                let after = self.goal(&thread);
                if error.method() == Some(SET)
                    && after.is_some_and(|after| {
                        after.goal_id == before.goal_id
                            && after.status == GoalStatus::UsageLimited.as_str()
                    })
                {
                    Some(not_started("queue_preflight_failed"))
                } else {
                    Some(unknown(&error))
                }
            }
            Ok(_) => {
                let after = self.goal(&thread);
                if after.is_none_or(|after| {
                    after.goal_id != before.goal_id || after.status != GoalStatus::Active.as_str()
                }) {
                    Some(result_unknown())
                } else {
                    None
                }
            }
        };
        if let Some(told) = told {
            channel.exit();
            return told;
        }
        let result = channel.call(ADD, Some(params));
        channel.exit();
        match result {
            Ok(result) => answer(&[
                ("outcome", word("accepted")),
                ("queue_id", queue_id(&result)),
            ]),
            Err(error) => unknown(&error),
        }
    }
}

/// The route core resumes the conversation with (P16).
pub struct GoalRoute(GoalHands);

impl Route for GoalRoute {
    fn resume(
        &self,
        thread_id: &str,
        still_unloaded: Option<&dyn Fn() -> bool>,
        _words: Option<&Str>,
        _client_id: Option<&str>,
    ) -> Value {
        self.0.resume(thread_id, still_unloaded)
    }
}

/// The channel core sends through (P5): v0.6.26's, or a try on an engine M2b was not made on.
pub struct GoalChannel {
    hands: GoalHands,
    attempt: Option<Try>,
}

impl GoalChannel {
    /// The try this channel carries, if it is one.
    pub fn attempt(&self) -> Option<&Try> {
        self.attempt.as_ref()
    }
}

impl Channel for GoalChannel {
    fn send(&self, thread_id: &str, prompt: &Str, client_id: Option<&str>) -> Value {
        self.hands
            .send(thread_id, prompt, client_id, self.attempt.as_ref())
    }
}

/// `GoalContinuation(paths, session=None, home=None, view=None, measured=None, clock=time.time)`.
pub struct GoalContinuation {
    pub paths: Paths,
    pub(crate) hands: GoalHands,
    pub(crate) seen: Arc<Mutex<BTreeMap<String, f64>>>,
}

impl GoalContinuation {
    pub fn new(paths: Paths, world: GoalWorld) -> GoalContinuation {
        GoalContinuation {
            paths,
            hands: GoalHands { world },
            seen: Arc::new(Mutex::new(BTreeMap::new())),
        }
    }

    fn now(&self) -> f64 {
        (self.hands.world.clock)()
    }

    /// **Test seam** (seat proxy5a2): what the reference's code is besides its hooks - the route and the channel a test
    /// calls on the code itself (`made.resume(...)`, `made.send(...)`).
    pub fn hands(&self) -> &GoalHands {
        &self.hands
    }

    /// The try's entry for `record`'s interruption, if one is in flight or fell back, with the key and the moment it
    /// was read at (`now`, else the world's clock). A world with no tries asks nothing at all - not even the clock - so
    /// every v0.6.26 world sees exactly the calls the reference makes.
    fn entry(
        &self,
        record: &Value,
        now: Option<f64>,
    ) -> Option<(String, super::goaltry::Entry, f64)> {
        let tries = self.hands.world.tries.as_ref()?;
        let Value::Str(id) = field(record, "interruption_id") else {
            return None;
        };
        let key = key_of(id.as_str()?);
        let now = now.unwrap_or_else(|| self.now());
        let entry = tries.entry(&key, now)?;
        Some((key, entry, now))
    }

    /// E1, conditions 2-5 of 2.2 (condition 1 is the caller's `limited`): the try P5 may name for `record`, if any.
    fn attempt(&self, record: &Value) -> Option<Try> {
        let world = &self.hands.world;
        let tries = world.tries.as_ref()?;
        if tries.in_flight(self.now()) >= super::goaltry::IN_FLIGHT_LIMIT || !tries.writable() {
            return None;
        }
        let engine = (world.engine)()?;
        let Value::Str(id) = field(record, "interruption_id") else {
            return None;
        };
        let key = key_of(id.as_str()?);
        if (world.held)(field(record, "thread_id")) != Some(true) {
            return None;
        }
        Some(Try { key, engine })
    }

    /// The goal as P23 and P14 compare it with the entry's: its digest and status, None where it cannot be read.
    fn goal_now(&self, record: &Value) -> Option<GoalNow> {
        self.hands
            .goal(field(record, "thread_id"))
            .map(|goal| GoalNow {
                digest: goal_digest(&goal.goal_id),
                status: goal.status,
            })
    }
}

impl Code for GoalContinuation {
    /// P16: this is the route for a conversation the running app does not hold, where its goal is paused by the usage
    /// limit; DEFER anywhere else.
    fn unloaded(&mut self, record: &Value) -> Spoke {
        if !matches!(record, Value::Object(_)) || !is(field(record, "holder"), APP_FREE) {
            return Ok(Said::Defer);
        }
        Ok(match self.hands.limited(record) {
            Some(_) => Said::Route(Box::new(GoalRoute(self.hands.clone()))),
            None => Said::Defer,
        })
    }

    /// P3: thread_available's HOLD while the goal is active, for at most HOLD_SECONDS; known_failure's
    /// VERIFIED_RESET for a usage limit whose recorded reset has passed while its goal is paused.
    fn gate(&mut self, name: &Value, record: &Value, _facts: &Value) -> Spoke {
        if is(name, "known_failure") {
            let verified =
                reset_verified_value(record, &Value::Float(self.now())).map_err(Raised::new)?;
            return Ok(if verified && self.hands.limited(record).is_some() {
                Said::Word(Alternative::VerifiedReset)
            } else {
                Said::Defer
            });
        }
        if !is(name, "thread_available") || !usage_record(record) {
            return Ok(Said::Defer);
        }
        // The maintainer's Q3 (2026-11-29): a try taken back is not held for the goal's runtime - the try just showed it did
        // not carry the conversation on - so the ordinary continuation goes as soon as core releases it.
        if self
            .entry(record, None)
            .is_some_and(|(_, entry, _)| entry.phase != Phase::Sent)
        {
            return Ok(Said::Defer);
        }
        let key = super::emptyreply::thread_key(field(record, "interruption_id"));
        let goal = self.hands.goal(field(record, "thread_id"));
        let mut seen = self.seen.lock().unwrap_or_else(PoisonError::into_inner);
        if goal.is_none_or(|goal| goal.status != GoalStatus::Active.as_str()) {
            seen.remove(&key);
            return Ok(Said::Defer);
        }
        let now = self.now();
        if !seen.contains_key(&key) && seen.len() >= SEEN_LIMIT {
            seen.clear();
        }
        let first = *seen.entry(key).or_insert(now);
        Ok(if (0.0..HOLD_SECONDS).contains(&(now - first)) {
            Said::Word(Alternative::Hold)
        } else {
            Said::Defer
        })
    }

    /// P5: the channel where M2b passed for the Codex in force and the goal is paused by the usage limit (v0.6.26); a
    /// try of it where M2b is unsettled and 2.2 holds (v0.6.27 beta); DEFER anywhere else - and for an interruption a
    /// try is in flight for or fell back from (one try per interruption).
    fn sender(&mut self, record: &Value) -> Spoke {
        // P5 asked for an interruption at all means core released its row. An entry still TAKING_BACK is one whose
        // FELL_BACK never reached the file (a failed write, a stop between the release and it) before a restart: it is
        // ended now as E6 ends it, before core's ordinary continuation exists, so P23 never takes that one back
        // (REVIEW-gf GFR-2). A world with no tries reads nothing here.
        if let Some((key, entry, now)) = self.entry(record, None) {
            if entry.phase == Phase::TakingBack
                && let Some(tries) = &self.hands.world.tries
            {
                let came = if entry.why.unwrap_or(Why::NotTaken) == Why::NotTaken {
                    Came::DidNot
                } else {
                    Came::Void
                };
                tries.ended(&key, came, true, now);
            }
            return Ok(Said::Defer);
        }
        let word = (self.hands.world.m2b)();
        if word != M2bWord::Pass && word != M2bWord::Unsettled {
            return Ok(Said::Defer);
        }
        let attempt = match word {
            M2bWord::Pass => None,
            _ => match self.attempt(record) {
                Some(attempt) => Some(attempt),
                None => return Ok(Said::Defer),
            },
        };
        if self.hands.limited(record).is_none() {
            return Ok(Said::Defer);
        }
        Ok(Said::Channel(Box::new(GoalChannel {
            hands: self.hands.clone(),
            attempt,
        })))
    }

    /// P23 (E3): NOT_CONFIRMED where the try's item is still queued past the window, or the goal or the engine changed;
    /// DEFER for a row no try of this process's file knows (a v0.6.26 send, a damaged file: core's own `expired`).
    fn verify(&mut self, record: &Value) -> Spoke {
        let now = match field(record, "now") {
            Value::Float(now) => Some(*now),
            Value::Int(now) => now.as_i64().map(|now| now as f64),
            _ => None,
        };
        let Some((key, entry, now)) = self.entry(record, now) else {
            return Ok(Said::Defer);
        };
        let (engine, goal) = if entry.phase == Phase::Sent {
            ((self.hands.world.engine)(), self.goal_now(record))
        } else {
            (None, None)
        };
        let Some(why) = decide(&entry, now, engine.as_deref(), goal.as_ref()) else {
            return Ok(Said::Defer);
        };
        if let Some(tries) = &self.hands.world.tries {
            tries.taking_back(&key, why, now);
        }
        Ok(Said::Word(Alternative::NotConfirmed))
    }

    /// Whether core is taking `record` back for this try's P23 answer (its entry is TAKING_BACK).
    fn taking_back(&mut self, record: &Value) -> Option<bool> {
        Some(
            self.entry(record, None)
                .is_some_and(|(_, entry, _)| entry.phase == Phase::TakingBack),
        )
    }

    /// P14 (E5-E8): what the try came to, once core moved its record.
    fn moved(&mut self, record: &Value, state: &str) -> Option<Result<(), Raised>> {
        let (key, entry, now) = self.entry(record, None)?;
        let tries = self.hands.world.tries.as_ref()?;
        if entry.phase == Phase::FellBack {
            if TERMINAL.contains(&state) {
                tries.drop_entry(&key, now);
            }
            return Some(Ok(()));
        }
        match state {
            "submitting" | "queued" | "withdrawn_unconfirmed" => {}
            "turn_started" => {
                // E5: a turn ran (on time, or taken late despite the delete). Nothing more is ever sent.
                let came = match self.goal_now(record) {
                    Some(goal)
                        if goal.digest == entry.goal
                            && (goal.status == GoalStatus::Active.as_str()
                                || goal.status == GoalStatus::Complete.as_str()) =>
                    {
                        Came::Worked
                    }
                    _ => Came::DidNot,
                };
                tries.ended(&key, came, false, now);
            }
            "submission_unknown" => tries.ended(&key, Came::Unknown, false, now),
            other => {
                // E6: core released our take-back to waiting - it sends the ordinary continuation. E8: anything else.
                let released = entry.phase == Phase::TakingBack
                    && is(field(record, "state"), "withdrawn_unconfirmed")
                    && is(
                        field(record, "last_error"),
                        car_machine::vocab_beta::CHANNEL_NOT_TAKEN,
                    )
                    && !TERMINAL.contains(&other);
                if released {
                    let came = if entry.why.unwrap_or(Why::NotTaken) == Why::NotTaken {
                        Came::DidNot
                    } else {
                        Came::Void
                    };
                    tries.ended(&key, came, true, now);
                } else {
                    tries.ended(&key, Came::Void, false, now);
                }
            }
        }
        Some(Ok(()))
    }
}

/// `make(paths)`: the capability's code with the world a code made from `paths` alone has.
pub fn make(paths: &Paths) -> Option<Box<dyn Code>> {
    make_with(paths, GoalWorld::bare())
}

/// `GoalContinuation(paths, ...)` with an entry point's or a test's own world.
pub fn make_with(paths: &Paths, world: GoalWorld) -> Option<Box<dyn Code>> {
    Some(Box::new(GoalContinuation::new(paths.clone(), world)))
}

#[cfg(test)]
mod tests {
    use super::{M2bWord, m2b_word};
    use crate::autocheck::Results;
    use crate::measured::Table;
    use crate::vocabulary::{AutoResult, Measurement, Verdict};
    use car_policy::plug::Point;

    const HERE: &str = "codex-cli 0.168.0-alpha.2";

    fn table(verdict: Verdict, on: &str) -> Table {
        Table::from([(Measurement::M2b, (verdict, on.to_owned()))])
    }

    fn checked(result: AutoResult) -> Results {
        Results::from([(Measurement::M2b, result)])
    }

    /// 2.1: a PASS here is v0.6.26's channel, a FAIL anywhere (or the automatic check's GONE) v0.6.26's DEFER; no verdict
    /// or a PASS on another Codex is unsettled - and the automatic check's PASS never stands in for M2b.
    #[test]
    fn m2b_word_is_the_route_table() {
        let none = Results::new();
        assert_eq!(
            m2b_word(Some(HERE), &table(Verdict::Pass, HERE), &none),
            M2bWord::Pass
        );
        assert_eq!(
            m2b_word(Some(HERE), &table(Verdict::Pass, "codex-cli 0.1.0"), &none),
            M2bWord::Unsettled
        );
        assert_eq!(
            m2b_word(Some(HERE), &Table::new(), &none),
            M2bWord::Unsettled
        );
        assert_eq!(
            m2b_word(Some(HERE), &table(Verdict::Fail, HERE), &none),
            M2bWord::Fail
        );
        assert_eq!(
            m2b_word(Some(HERE), &Table::new(), &checked(AutoResult::Fail)),
            M2bWord::Fail
        );
        assert_eq!(
            m2b_word(
                Some(HERE),
                &table(Verdict::Pass, "codex-cli 0.1.0"),
                &checked(AutoResult::Pass)
            ),
            M2bWord::Unsettled
        );
        assert_eq!(
            m2b_word(None, &table(Verdict::Pass, HERE), &none),
            M2bWord::Unknown
        );
        assert_eq!(M2bWord::of_pass(true), M2bWord::Pass);
        assert_eq!(M2bWord::of_pass(false), M2bWord::Unknown);
    }

    /// Q-B "and M2b" (v0.6.27 beta.2, seat nt-c): a FAIL made on another Codex is unsettled - the try decides - while a
    /// FAIL made on the Codex in force, or one with the automatic check's GONE here, stays v0.6.26's DEFER. Before nt-c
    /// every FAIL was `Fail` (GF2's 2.1: "FAIL on any Codex -> DEFER").
    #[test]
    fn a_fail_on_another_codex_no_longer_narrows_the_try() {
        let none = Results::new();
        for elsewhere in ["codex-cli 0.1.0", "codex-cli 0.167.0-alpha.3.2", ""] {
            assert_eq!(
                m2b_word(Some(HERE), &table(Verdict::Fail, elsewhere), &none),
                M2bWord::Unsettled,
                "a FAIL made on {elsewhere:?}"
            );
            assert_eq!(
                m2b_word(
                    Some(HERE),
                    &table(Verdict::Fail, elsewhere),
                    &checked(AutoResult::Fail)
                ),
                M2bWord::Fail,
                "a FAIL made on {elsewhere:?} with M2b's calls gone here"
            );
            assert_eq!(
                m2b_word(
                    Some(HERE),
                    &table(Verdict::Fail, elsewhere),
                    &checked(AutoResult::Pass)
                ),
                M2bWord::Unsettled,
                "the automatic check's PASS changes nothing"
            );
        }
        assert_eq!(
            m2b_word(Some(HERE), &table(Verdict::Fail, HERE), &none),
            M2bWord::Fail
        );
        assert_eq!(
            m2b_word(
                Some(HERE),
                &table(Verdict::Fail, HERE),
                &checked(AutoResult::Pass)
            ),
            M2bWord::Fail
        );
        assert_eq!(
            m2b_word(None, &table(Verdict::Fail, "codex-cli 0.1.0"), &none),
            M2bWord::Unknown
        );
    }

    /// P23 is goal_continuation's alone, a point the plug does not keep for itself, asked through `answers_at` while the
    /// definition's `points` (listed, compared with v0.6.26) stay the tag's.
    #[test]
    fn p23_is_goal_continuations_beta_point() {
        use crate::registry::{self, BETA_POINTS};
        assert_eq!(BETA_POINTS, &[(super::CAPABILITY, Point::Verify)]);
        for (_, point) in BETA_POINTS {
            assert!(Point::BETA.contains(point));
            assert!(!registry::capability_points().contains(point));
        }
        let shipped = registry::Registry::new(registry::definitions()).expect("registry");
        let asked: Vec<&str> = shipped
            .at(Point::Verify)
            .into_iter()
            .map(|definition| definition.id.as_str())
            .collect();
        assert_eq!(asked, [super::CAPABILITY]);
        let goal = shipped.get(super::CAPABILITY).expect("goal_continuation");
        assert!(!goal.points.contains(&Point::Verify));
        assert_eq!(goal.points, [Point::Gates, Point::Sender, Point::Unloaded]);
    }
}
