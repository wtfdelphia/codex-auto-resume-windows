//! Seat rcnow (v0.6.27 beta.2; the maintainer's Q-C revised 2026-12-04, "일단 우리 앱이 바로 시도", DECISIONS.md "The
//! narrowed-capability questions asked again"): reset_credit's automatic spend is TRIED on a Codex where MR neither passed
//! nor failed. Per engine three states (`localproof`'s `Gate::Tried`): UNTRIED (nothing recorded) - a due rule spends on
//! its own exactly as on a PROVEN engine, the attempt begun in the evidence before the consume, the answer verified by the
//! same read a person's click gets (one detailed reading, a second 30 s later where only the window lags); PROVEN (the
//! last spend verified) - later due rules spend on their own; NARROWED (a contradiction or an unknown since) - Ask first,
//! until a verified spend (a person's Use now) opens it again. RT1-RT11 below, one test each.
//!
//! The world is the advusage probe's scripted one (nt-b's `narrowtry_credit` harness) over scratch homes under %TEMP%;
//! nothing is started, no real Codex is asked, no credit is spent.
//!
//! Run: `cargo test --locked -p car-adv --test rcnow_credit` (in advanced/rust).

#[path = "../examples/advusage/world.rs"]
#[allow(dead_code)]
mod world;

use std::sync::atomic::Ordering;
use std::sync::{Arc, Mutex, PoisonError};

use car_adv::engine::credits::ResetCredit;
use car_adv::engine::localproof::{LocalProof, MemoryFile, Outcome, Route};
use car_adv::engine::narrowed::Narrowing;
use car_adv::engine::usage;
use car_adv::measured::Table;
use car_adv::registry;
use car_adv::state::AdvancedState;
use car_adv::state::calls::{self, Call};
use car_adv::state::scoped::Scoped;
use car_adv::state::seam::Tokens;
use car_adv::statement::Catalogs;
use car_adv::vocabulary::{Measurement, Verdict};
use car_config::Paths;
use car_machine::json::{Map, Value};

const NOW: f64 = 1_764_000_000.0;
const ENGINE: &str = "0.170.0";
const RESET5: i64 = 1_764_000_000 + 3 * 3600;

#[derive(Debug)]
/// No links here (the advusage world reaches for `crate::Links`).
struct Links;

impl car_config::Links for Links {
    fn is_symlink(&self, _path: &std::path::Path) -> bool {
        false
    }
}

struct Counter(Mutex<u64>);

impl Tokens for Counter {
    fn hex(&self, count: usize) -> String {
        let mut held = self.0.lock().unwrap_or_else(PoisonError::into_inner);
        *held += 1;
        format!("{:0>width$x}", *held, width = count * 2)
    }
}

fn json(text: &str) -> Value {
    car_machine::compat::loads(text).expect("JSON")
}

/// Codex's `account/rateLimits/read` reply: the five-hour window at `used` %, resetting at `reset_at`, `credits` left.
fn reply(used: i64, reset_at: i64, credits: i64, allowed: bool) -> String {
    format!(
        r#"{{"reply": {{"accountId": "acct_ExampleUser_1234", "planType": "pro", "ordinaryUsageAllowed": {allowed},
        "rateLimitsByLimitId": {{"codex": {{"limitId": "codex", "limitName": "ExampleUser's plan", "planType": "pro",
        "primary": {{"usedPercent": {used}, "windowDurationMins": 300, "resetsAt": {reset_at}}}}}}},
        "rateLimitResetCredits": {{"availableCount": {credits}, "credits": [{{"id": "rc_ExampleUser",
        "title": "Reset credit", "description": "x", "grantedAt": {granted}, "expiresAt": {expires},
        "resetType": "codexRateLimits", "status": "available"}}]}}}}}}"#,
        granted = 1_764_000_000 - 86_400,
        expires = 1_764_000_000 + 30 * 86_400,
    )
}

struct Home {
    paths: Paths,
    state: Arc<AdvancedState>,
    clock: Arc<Mutex<f64>>,
    verdicts: Arc<Mutex<Map>>,
}

fn home(name: &str) -> Home {
    let folder = std::env::temp_dir().join(format!(
        "car-v0627-rcnow-credit-{name}-{}",
        std::process::id()
    ));
    let _ = std::fs::remove_dir_all(&folder);
    std::fs::create_dir_all(&folder).expect("a scratch home");
    let text = folder.to_string_lossy().into_owned();
    let paths = Paths::new(
        Some(&text),
        &text,
        &|_| None,
        car_config::Os::here(false, Arc::new(Links)),
    )
    .expect("the home's paths");
    let clock = Arc::new(Mutex::new(NOW));
    let reading = Arc::clone(&clock);
    let state = Arc::new(AdvancedState::new(
        paths.clone(),
        Arc::new(registry::shipped(false).expect("the shipped registry")),
        Box::new(move || *reading.lock().unwrap_or_else(PoisonError::into_inner)),
        Arc::new(Counter(Mutex::new(0))) as Arc<dyn Tokens>,
    ));
    Home {
        paths,
        state,
        clock,
        verdicts: Arc::new(Mutex::new(Map::new())),
    }
}

impl Home {
    fn call(&self, method: &str, args: Vec<Value>, kwargs: Map) -> Value {
        calls::call(
            &self.state,
            method,
            Call {
                args: &args,
                kwargs: &kwargs,
            },
        )
        .expect(method)
    }

    fn verdict(&self, measurement: &str, word: &str) {
        self.verdicts
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .insert(measurement.into(), Value::from(word));
    }

    /// The code's scope: on, armed for nothing, the verdicts this home holds (`mu` passed, as the tag's own tests).
    fn bound(&self) -> usage::Bound {
        let state = Arc::clone(&self.state);
        let verdicts = Arc::clone(&self.verdicts);
        usage::Bound::new(Arc::new(move |act: &mut dyn FnMut(&Scoped<'_>)| {
            let held = verdicts
                .lock()
                .unwrap_or_else(PoisonError::into_inner)
                .clone();
            let on = || true;
            let verdict = move |measurement: &Value| {
                held.get(car_machine::pytext::py_str(measurement).as_str())
                    .cloned()
                    .unwrap_or(Value::Null)
            };
            let armed = |_: &Value| false;
            act(&Scoped {
                state: &state,
                capability: Value::from("reset_credit"),
                on: Some(&on),
                verdict: Some(&verdict),
                armed: Some(&armed),
            });
            true
        }))
    }

    fn at(&self, seconds: f64) {
        *self.clock.lock().unwrap_or_else(PoisonError::into_inner) = NOW + seconds;
    }

    fn rule(&self, ordinal: i64, ask_first: bool) {
        let mut kwargs = Map::new();
        kwargs.insert("ask_first".into(), Value::Bool(ask_first));
        self.call(
            "add_reset_rule",
            vec![
                Value::from("reset_credit"),
                Value::from("codex"),
                Value::from(300),
                Value::from(ordinal),
            ],
            kwargs,
        );
    }

    fn spends(&self) -> Vec<Value> {
        match self.call("credit_spends", Vec::new(), Map::new()) {
            Value::Array(items) => items,
            other => panic!("credit_spends: {other:?}"),
        }
    }

    fn reasons(&self) -> Vec<String> {
        let mut kwargs = Map::new();
        kwargs.insert("pending".into(), Value::Null);
        match self.call("reset_rules", Vec::new(), kwargs) {
            Value::Array(items) => items
                .iter()
                .map(|rule| match rule {
                    Value::Object(map) => {
                        car_machine::pytext::py_str(map.get("reason").unwrap_or(&Value::Null))
                    }
                    _ => String::new(),
                })
                .collect(),
            other => panic!("reset_rules: {other:?}"),
        }
    }

    fn proof(&self) -> LocalProof {
        LocalProof::real(&self.paths)
    }

    fn file(&self) -> std::path::PathBuf {
        std::path::Path::new(&self.paths.advanced_dir).join("localproof.json")
    }

    /// A fresh advanced state on the same PC: this home's evidence file carried to a new home (the scripted windows
    /// of a second scenario then start from nothing, as the tag's own scenario does).
    fn carried(&self, name: &str) -> Home {
        let next = home(name);
        std::fs::create_dir_all(&next.paths.advanced_dir).unwrap();
        if self.file().exists() {
            std::fs::copy(self.file(), next.file()).unwrap();
        }
        *next.verdicts.lock().unwrap() = self.verdicts.lock().unwrap().clone();
        next
    }
}

fn table(entries: &[(Measurement, Verdict, &str)]) -> Table {
    entries
        .iter()
        .map(|(measurement, verdict, on)| (*measurement, (*verdict, (*on).to_owned())))
        .collect()
}

fn narrowing(home: &Home, engine: Option<&str>, table: Table) -> Narrowing {
    let engine = engine.map(str::to_owned);
    Narrowing {
        engine: Arc::new(move || engine.clone()),
        table: Arc::new(move |_| Some(table.clone())),
        proof: Arc::new(home.proof()),
    }
}

fn world(replies: &[String]) -> Arc<world::Shared> {
    let text = format!(
        r#"{{"view": {{"records": [{{"category": "usage_limit", "state": "waiting_reset", "detected_at": {detected}}}]}},
        "session": {{"replies": [{replies}]}}}}"#,
        detected = 1_764_000_000 - 50,
        replies = replies.join(", ")
    );
    world::Shared::new(
        json(&text),
        Arc::new(Catalogs::new(String::new(), Box::new(|| "en".to_owned()))),
    )
}

fn code(home: &Home, shared: &Arc<world::Shared>, narrowed: Option<Narrowing>) -> ResetCredit {
    let made = shared.world_of();
    let mut code = ResetCredit::new(home.paths.clone(), made.open.clone(), made.keys.clone());
    code.bind_to(home.bound());
    if let Some(narrowed) = narrowed {
        code.narrow_with(narrowed);
    }
    code
}

fn look(code: &ResetCredit, shared: &Arc<world::Shared>) -> Value {
    let view = world::ScriptView(shared);
    let mut guards = shared.guards();
    code.look(&view, &mut guards).expect("the look")
}

/// The person's Use now on a full window: one look spends (as v0.6.26) - the replies: the look's reading, the spend's
/// detailed reading, the consume's answer, then (`after`) the reading the narrowing asks right after a `reset`.
fn use_now(
    home: &Home,
    narrowed: Option<Narrowing>,
    answer: &str,
    after: &str,
) -> Arc<world::Shared> {
    home.rule(0, false);
    let shared = world(&[
        reply(100, RESET5, 2, false),
        reply(100, RESET5, 2, false),
        answer.to_owned(),
        after.to_owned(),
    ]);
    let code = code(home, &shared, narrowed);
    look(&code, &shared);
    shared
}

/// A rule waiting for the next filling (ordinal 1): looks at 0 (half full) and 301 (full: due); where it spends, the
/// consume answers `reset` and the reading after shows it worked.
fn due_rule(home: &Home, narrowed: Option<Narrowing>, ask_first: bool) -> Arc<world::Shared> {
    home.rule(1, ask_first);
    let shared = world(&[
        reply(50, RESET5, 2, false),
        reply(100, RESET5, 2, false),
        reply(100, RESET5, 2, false),
        r#"{"reply": {"outcome": "reset"}}"#.to_owned(),
        reply(5, RESET5 + 18_000, 1, true),
    ]);
    let code = code(home, &shared, narrowed);
    for at in LOOKS {
        home.at(at);
        look(&code, &shared);
    }
    shared
}

/// The first three looks of the tag's own scenario (diffs_advusage_codes `CreditDiff`): the rule adopts its base, sees
/// the window fill, and is due at the third.
const LOOKS: [f64; 3] = [0.0, 301.0, 901.0];

const RESET: &str = r#"{"reply": {"outcome": "reset"}}"#;

fn record(home: &Home) -> Option<(i64, i64, i64, i64)> {
    home.proof()
        .record(Route::ResetCreditAutoSpend, ENGINE, NOW + 9_999.0)
        .map(|found| {
            (
                found.verified,
                found.contradicted,
                found.unknown,
                found.streak,
            )
        })
}

fn consumes(shared: &Arc<world::Shared>) -> usize {
    let log = shared.take_log();
    car_machine::json::to_string(&log, &car_machine::json::Options::new())
        .unwrap()
        .matches("\"session.submit\"")
        .count()
}

fn plant(home: &Home, engine: &str, outcome: Outcome) {
    assert!(
        home.proof()
            .record_outcome(Route::ResetCreditAutoSpend, engine, outcome, NOW - 60.0)
    );
}

/// A due rule (ordinal 1) whose spend is answered `answer` and read back by `after` (each reading after it in order):
/// the looks of `due_rule`, then one more at the check 30 s on, where a window that lagged is read once more.
fn due_with(
    home: &Home,
    narrowed: Narrowing,
    ask_first: bool,
    answer: &str,
    after: &[String],
) -> Arc<world::Shared> {
    home.rule(1, ask_first);
    let mut replies = vec![
        reply(50, RESET5, 2, false),
        reply(100, RESET5, 2, false),
        reply(100, RESET5, 2, false),
        answer.to_owned(),
    ];
    replies.extend(after.iter().cloned());
    let shared = world(&replies);
    let code = code(home, &shared, Some(narrowed));
    for at in LOOKS.into_iter().chain([LOOKS[2] + SECOND]) {
        home.at(at);
        look(&code, &shared);
    }
    shared
}

/// `credits::SECOND_READING_AFTER`: a check this long after the spend reads a lagging window once more.
const SECOND: f64 = 30.0;

fn asks(home: &Home) -> bool {
    home.spends().is_empty() && home.reasons().contains(&"ask_first".to_owned())
}

/// The control each "asks" test carries (so that each fails where an untried engine would not try): the same due rule
/// on a fresh home whose engine is UNTRIED spends on its own and is kept PROVEN.
fn control_tries(name: &str) {
    let home = home(&format!("{name}-control"));
    due_rule(
        &home,
        Some(narrowing(&home, Some(ENGINE), Table::new())),
        false,
    );
    assert_eq!(home.spends().len(), 1, "{name}: an untried engine tries");
    assert_eq!(record(&home), Some((1, 0, 0, 1)), "{name}");
}

#[test]
fn rt1_an_untried_engines_automatic_spend_verified_proves_it_and_later_spends_go_on_their_own() {
    let home = home("rt1");
    let narrowed = narrowing(&home, Some(ENGINE), Table::new());
    let shared = due_rule(&home, Some(narrowed), false);
    assert_eq!(home.spends().len(), 1, "the try spent on its own");
    assert_eq!(consumes(&shared), 1, "one consume, never a second");
    assert!(!home.reasons().contains(&"ask_first".to_owned()));
    assert_eq!(record(&home), Some((1, 0, 0, 1)), "PROVEN");
    assert_eq!(home.proof().in_flight(NOW + 1_000.0), 0);
    // Later, on the same engine: on its own again, read back again.
    let next = home.carried("rt1b");
    due_rule(
        &next,
        Some(narrowing(&next, Some(ENGINE), Table::new())),
        false,
    );
    assert_eq!(next.spends().len(), 1);
    assert_eq!(record(&next), Some((2, 0, 0, 2)));
}

#[test]
fn rt1_a_window_that_lags_is_read_once_more_thirty_seconds_on() {
    let home = home("rt1-lag");
    let narrowed = narrowing(&home, Some(ENGINE), Table::new());
    due_with(
        &home,
        narrowed,
        false,
        RESET,
        &[
            reply(100, RESET5, 1, true),
            reply(5, RESET5 + 18_000, 1, true),
        ],
    );
    assert_eq!(home.spends().len(), 1);
    assert_eq!(
        record(&home),
        Some((1, 0, 0, 1)),
        "PROVEN at the second reading"
    );
}

/// Seat gate1fix: the watcher reaches a credit's code only through its tick (P8), and once the due rule has spent no rule
/// of this capability waits any more - so while a second reading is owed the tick still hands an errand from its due
/// time on (before it, DEFER as ever), or the check 30 s on never reads the lagging window and the try stays in flight.
#[test]
fn rt1_the_watchers_tick_reaches_a_second_reading_owed_once_it_is_due() {
    use car_adv::capabilities::{Code, Said};

    let home = home("rt1-tick");
    let narrowed = narrowing(&home, Some(ENGINE), Table::new());
    home.rule(1, false);
    let shared = world(&[
        reply(50, RESET5, 2, false),
        reply(100, RESET5, 2, false),
        reply(100, RESET5, 2, false),
        RESET.to_owned(),
        reply(100, RESET5, 1, true),
        reply(5, RESET5 + 18_000, 1, true),
    ]);
    let mut code = code(&home, &shared, Some(narrowed));
    for at in LOOKS {
        home.at(at);
        look(&code, &shared);
    }
    assert_eq!(home.spends().len(), 1);
    let view = world::ScriptView(&shared);
    home.at(LOOKS[2] + SECOND - 1.0);
    assert!(
        matches!(code.tick(&view), Ok(Said::Defer)),
        "not due yet: no errand"
    );
    home.at(LOOKS[2] + SECOND);
    let Ok(Said::Errand(errand)) = code.tick(&view) else {
        panic!("a second reading owed and due: the tick hands an errand");
    };
    let mut guards = shared.guards();
    errand.run(&view, &mut guards).expect("the errand");
    assert_eq!(
        record(&home),
        Some((1, 0, 0, 1)),
        "PROVEN at the watcher's check 30 s on"
    );
    home.at(LOOKS[2] + SECOND + 60.0);
    assert!(
        matches!(code.tick(&view), Ok(Said::Defer)),
        "nothing owed any more: DEFER as v0.6.26"
    );
}

#[test]
fn rt2_an_untried_engines_try_contradicted_narrows_it_and_the_next_due_rule_asks() {
    for (label, after) in [
        ("two", vec![reply(5, RESET5 + 18_000, 0, true)]),
        (
            "unmoved",
            vec![reply(100, RESET5, 1, true), reply(100, RESET5, 1, true)],
        ),
        ("not-allowed", vec![reply(5, RESET5 + 18_000, 1, false)]),
    ] {
        let home = home(&format!("rt2-{label}"));
        let narrowed = narrowing(&home, Some(ENGINE), Table::new());
        due_with(&home, narrowed, false, RESET, &after);
        assert_eq!(home.spends().len(), 1, "{label}: the try itself spent");
        assert_eq!(record(&home), Some((0, 1, 0, 0)), "{label}: NARROWED");
        let next = home.carried(&format!("rt2b-{label}"));
        due_rule(
            &next,
            Some(narrowing(&next, Some(ENGINE), Table::new())),
            false,
        );
        assert!(asks(&next), "{label}: the next due rule asks first");
    }
}

#[test]
fn rt3_an_unknown_outcome_after_a_try_ends_the_rule_unknown_trips_and_never_consumes_again() {
    let home = home("rt3");
    let narrowed = narrowing(&home, Some(ENGINE), Table::new());
    home.rule(1, false);
    let shared = world(&[
        reply(50, RESET5, 2, false),
        reply(100, RESET5, 2, false),
        reply(100, RESET5, 2, false),
        r#"{"reply": {}}"#.to_owned(),
        reply(100, RESET5, 2, false),
        reply(100, RESET5, 2, false),
    ]);
    let code = code(&home, &shared, Some(narrowed.clone()));
    for at in LOOKS {
        home.at(at);
        look(&code, &shared);
    }
    assert_eq!(home.spends().len(), 1);
    assert_eq!(
        narrowed.proof.in_flight(NOW + 902.0),
        1,
        "begun before the consume"
    );
    home.at(901.0 + 601.0);
    let tripped = look(&code, &shared);
    let tripped =
        car_machine::json::to_string(&tripped, &car_machine::json::Options::new()).unwrap();
    assert!(tripped.contains("submission_unknown"), "K7: {tripped}");
    assert_eq!(
        consumes(&shared),
        1,
        "no second consume (the same-key retry is MR-pass-only)"
    );
    let spends = home.spends();
    assert_eq!(spends.len(), 1);
    let spend =
        car_machine::json::to_string(&spends[0], &car_machine::json::Options::new()).unwrap();
    assert!(spend.contains("\"unknown\""), "{spend}");
    assert_eq!(narrowed.proof.in_flight(NOW + 1_503.0), 0);
    assert_eq!(record(&home), Some((0, 0, 1, 0)), "NARROWED");
    let next = home.carried("rt3b");
    due_rule(
        &next,
        Some(narrowing(&next, Some(ENGINE), Table::new())),
        false,
    );
    assert!(asks(&next));
}

#[test]
fn rt4_a_restart_with_a_try_pending_narrows_the_engine() {
    control_tries("rt4");
    let home = home("rt4");
    let narrowed = narrowing(&home, Some(ENGINE), Table::new());
    assert!(narrowed.proof.begin(
        "left-by-a-restart",
        Route::ResetCreditAutoSpend,
        ENGINE,
        NOW
    ));
    // A new process over the same home: the attempt left (consumed, never read back) ends unknown at its first read.
    assert_eq!(record(&home), Some((0, 0, 1, 0)));
    due_rule(
        &home,
        Some(narrowing(&home, Some(ENGINE), Table::new())),
        false,
    );
    assert!(asks(&home), "NARROWED: the due rule asks first");
}

#[test]
fn rt5_an_evidence_file_that_cannot_be_written_means_no_try_and_the_rule_asks() {
    control_tries("rt5");
    let home = home("rt5");
    let file = MemoryFile::default();
    file.refuse.store(true, Ordering::SeqCst);
    let narrowed = Narrowing {
        engine: Arc::new(|| Some(ENGINE.to_owned())),
        table: Arc::new(|_| Some(Table::new())),
        proof: Arc::new(LocalProof::new(Box::new(file))),
    };
    let shared = due_rule(&home, Some(narrowed), false);
    assert!(asks(&home));
    assert_eq!(consumes(&shared), 0);
    // A damaged real file: refused, kept, and the rule asks.
    let damaged = home.carried("rt5b");
    std::fs::create_dir_all(&damaged.paths.advanced_dir).unwrap();
    std::fs::write(damaged.file(), b"{damaged").unwrap();
    due_rule(
        &damaged,
        Some(narrowing(&damaged, Some(ENGINE), Table::new())),
        false,
    );
    assert!(asks(&damaged));
    assert_eq!(std::fs::read(damaged.file()).unwrap(), b"{damaged");
}

#[test]
fn rt6_a_narrowed_engine_is_proven_again_by_a_persons_verified_click() {
    control_tries("rt6");
    let home = home("rt6");
    plant(&home, ENGINE, Outcome::Contradicted);
    use_now(
        &home,
        Some(narrowing(&home, Some(ENGINE), Table::new())),
        RESET,
        &reply(5, RESET5 + 18_000, 1, true),
    );
    assert_eq!(home.spends().len(), 1, "the person's spend goes");
    assert_eq!(record(&home), Some((1, 1, 0, 1)), "PROVEN again");
    let next = home.carried("rt6b");
    due_rule(
        &next,
        Some(narrowing(&next, Some(ENGINE), Table::new())),
        false,
    );
    assert_eq!(next.spends().len(), 1, "on its own again");
}

#[test]
fn rt7_an_engine_change_starts_the_new_engine_untried() {
    let home = home("rt7");
    plant(&home, "0.169.0", Outcome::Contradicted);
    due_rule(
        &home,
        Some(narrowing(&home, Some(ENGINE), Table::new())),
        false,
    );
    assert_eq!(
        home.spends().len(),
        1,
        "the new engine's first due rule is its try"
    );
    assert_eq!(record(&home), Some((1, 0, 0, 1)));
    let old = home
        .proof()
        .record(Route::ResetCreditAutoSpend, "0.169.0", NOW + 9_999.0)
        .map(|found| (found.verified, found.contradicted, found.streak));
    assert_eq!(old, Some((0, 1, 0)), "the old engine's record is its own");
}

#[test]
fn rt8_mr_failed_on_the_engine_in_force_asks_and_never_tries() {
    control_tries("rt8");
    let home = home("rt8");
    home.verdict("mr", "fail");
    let failed = table(&[(Measurement::Mr, Verdict::Fail, ENGINE)]);
    let shared = due_rule(&home, Some(narrowing(&home, Some(ENGINE), failed)), false);
    assert!(asks(&home));
    assert_eq!(consumes(&shared), 0);
    assert!(!home.file().exists(), "nothing begun");
}

#[test]
fn rt9_ask_me_first_asks_and_never_tries() {
    control_tries("rt9");
    let home = home("rt9");
    let shared = due_rule(
        &home,
        Some(narrowing(&home, Some(ENGINE), Table::new())),
        true,
    );
    assert!(asks(&home));
    assert_eq!(consumes(&shared), 0);
    assert!(!home.file().exists(), "nothing begun");
}

#[test]
fn rt10_the_daily_cap_reached_means_no_try() {
    control_tries("rt10");
    let home = home("rt10");
    home.rule(1, false);
    for (occasion, key) in [
        (90, "00000000-0000-4000-8000-0000000000a1"),
        (91, "00000000-0000-4000-8000-0000000000a2"),
    ] {
        let mut kwargs = Map::new();
        kwargs.insert("at".into(), Value::from(NOW - 3_600.0));
        let spend = home.call(
            "add_credit_spend",
            vec![
                Value::from(1),
                Value::from("codex"),
                Value::from(300),
                Value::from(occasion),
                Value::from(key),
            ],
            kwargs,
        );
        home.call(
            "finish_credit_spend",
            vec![spend, Value::from("reset")],
            Map::new(),
        );
    }
    let shared = world(&[
        reply(50, RESET5, 2, false),
        reply(100, RESET5, 2, false),
        reply(100, RESET5, 2, false),
        RESET.to_owned(),
        reply(5, RESET5 + 18_000, 1, true),
    ]);
    let code = code(
        &home,
        &shared,
        Some(narrowing(&home, Some(ENGINE), Table::new())),
    );
    for at in LOOKS {
        home.at(at);
        look(&code, &shared);
    }
    assert_eq!(consumes(&shared), 0, "no consume past the cap");
    assert_eq!(home.spends().len(), 2, "only the two earlier spends");
    assert!(home.reasons().contains(&"bound".to_owned()));
    assert!(!home.file().exists(), "nothing begun");
}

#[test]
fn rt11_a_pending_attempt_blocks_every_other_automatic_spend() {
    control_tries("rt11");
    for (label, planted) in [("untried", None), ("proven", Some(Outcome::Verified))] {
        let home = home(&format!("rt11-{label}"));
        if let Some(outcome) = planted {
            plant(&home, ENGINE, outcome);
        }
        let narrowed = narrowing(&home, Some(ENGINE), Table::new());
        // A spend begun as evidence (a person's Use now, another rule's try) whose outcome is not known yet.
        assert!(
            narrowed
                .proof
                .begin("in-flight", Route::ResetCreditAutoSpend, ENGINE, NOW)
        );
        let shared = due_rule(&home, Some(narrowed.clone()), false);
        assert!(asks(&home), "{label}");
        assert_eq!(consumes(&shared), 0, "{label}");
        assert_eq!(narrowed.proof.in_flight(NOW + 1_000.0), 1, "{label}");
    }
}

/// b2fix (beta.2 review): a window that lags is read once more at a later check, never by holding up this one - the
/// errand runs inside the engine's check, and a 30 s wait there stalled the watcher's whole check. Until the second
/// reading the attempt stays in flight (begun before the consume; a restart in between ends it unknown, RT4).
#[test]
fn rt1_a_lagging_windows_second_reading_never_holds_up_the_check() {
    let home = home("rt1-prompt");
    let narrowed = narrowing(&home, Some(ENGINE), Table::new());
    home.rule(1, false);
    let shared = world(&[
        reply(50, RESET5, 2, false),
        reply(100, RESET5, 2, false),
        reply(100, RESET5, 2, false),
        RESET.to_owned(),
        reply(100, RESET5, 1, true),
        reply(5, RESET5 + 18_000, 1, true),
    ]);
    let made = shared.world_of();
    // The product's own way of waiting: no test hook.
    let mut code = ResetCredit::new(home.paths.clone(), made.open.clone(), made.keys.clone());
    code.bind_to(home.bound());
    code.narrow_with(narrowed.clone());
    // Each check on its own, not the three together: the hold this guards against is one 30 s wait inside one check,
    // which a 20 s limit per check still catches on any runner. A limit on the whole loop measured the runner instead:
    // beta.8's first release run (49295216440) took 13.7 s for the three looks on a runner that ran this whole test
    // binary in 38 s, where every other run took 15.6 s.
    let mut slowest = std::time::Duration::ZERO;
    for at in LOOKS {
        home.at(at);
        let started = std::time::Instant::now();
        look(&code, &shared);
        slowest = slowest.max(started.elapsed());
    }
    assert!(
        slowest < std::time::Duration::from_secs(20),
        "every check returned promptly: the slowest took {:?}",
        slowest
    );
    assert_eq!(home.spends().len(), 1);
    assert_eq!(
        narrowed.proof.in_flight(NOW + 902.0),
        1,
        "the first reading showed the window unmoved: not judged yet"
    );
    home.at(901.0 + 10.0);
    look(&code, &shared);
    assert_eq!(
        narrowed.proof.in_flight(NOW + 912.0),
        1,
        "a check before the 30 s does not read again"
    );
    home.at(901.0 + 60.0);
    look(&code, &shared);
    assert_eq!(narrowed.proof.in_flight(NOW + 962.0), 0);
    assert_eq!(
        record(&home),
        Some((1, 0, 0, 1)),
        "PROVEN at the next check's reading"
    );
    assert_eq!(consumes(&shared), 1, "one consume, never a second");
}
