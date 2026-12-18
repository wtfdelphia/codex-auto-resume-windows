//! The soak's memory probe over this edition (seat advmem), built only with the feature `soak-probe`; never in a shipped build
//! (car-adv-host's tests/panic_feature.rs reads the release DLL for the probe's variable).
//!
//! car-watcher's probe writes one line after a tick, at most every 30 s; this hands it, beside core's own sizes, how many
//! entries each long-lived collection of the runtime and of the capabilities' codes holds, the bytes of this state's own
//! page cache (`adv_cache`; the state attached to core's connection is in `store_cache`) and the size of
//! advanced.sqlite. Numbers and field names only.

use std::any::Any;
use std::sync::{Arc, Mutex, MutexGuard, PoisonError, Weak};

use crate::engine::{
    compact::CompactContinue, earlyreset::EarlyReset, emptyreply::EmptyResponse,
    fallback::ModelFallback, foropen::QueueForOpen, goal::GoalContinuation,
    headless::HeadlessRunCode, localproof::LocalProof, subagent::SubagentParent,
    usagestop::UsageStop,
};
use crate::runtime::{Runtime, Shared};

type Sizes = Vec<(&'static str, usize)>;

/// From now on the probe's lines carry this runtime's sizes, while it lives.
pub(crate) fn watch(made: &Arc<Shared>) {
    let held: Weak<Shared> = Arc::downgrade(made);
    car_watcher::probe::more(Box::new(move || {
        held.upgrade()
            .map_or_else(Vec::new, |shared| shared.enter(sizes))
    }));
}

fn held<T>(of: &Mutex<T>) -> MutexGuard<'_, T> {
    of.lock().unwrap_or_else(PoisonError::into_inner)
}

/// What the runtime and the codes it made hold, by name.
fn sizes(runtime: &Runtime) -> Sizes {
    let file = std::fs::metadata(&runtime.state.path).map_or(0, |found| found.len() as usize);
    let proofs = LocalProof::shared(&runtime.paths);
    let mut found = vec![
        ("adv_cache", runtime.state.probe_cache()),
        ("adv_file", file),
        ("adv_codes", runtime.code.borrow().len()),
        ("adv_down_at", runtime.down_at.borrow().len()),
        ("adv_acted", runtime.acted.borrow().len()),
        ("adv_pooled", runtime.pooled.borrow().len()),
        ("adv_texted", runtime.texted.borrow().len()),
        ("adv_noted", runtime.noted.borrow().len()),
        ("adv_skipped", runtime.skipped.borrow().len()),
        ("adv_owed", runtime.arming.owed.borrow().len()),
        ("adv_ids_leaked", held(&crate::arming::LEAKED).len()),
        ("adv_codex_kept", crate::codex::kept::probe_kept()),
        (
            "adv_proofs",
            held(&proofs.held)
                .as_ref()
                .map_or(0, |proofs| proofs.records.len() + proofs.pending.len()),
        ),
    ];
    for code in runtime.code.borrow().values() {
        if let Ok(code) = code.try_borrow() {
            let code: &dyn Any = &**code;
            found.extend(of_code(code));
        }
    }
    found
}

/// How many entries each of a code's own collections holds; nothing for a code that keeps none.
fn of_code(code: &dyn Any) -> Sizes {
    if let Some(code) = code.downcast_ref::<CompactContinue>() {
        return vec![("compact_routes", code.routes.len())];
    }
    if let Some(code) = code.downcast_ref::<EarlyReset>() {
        return vec![("early_released", code.released.len())];
    }
    if let Some(code) = code.downcast_ref::<EmptyResponse>() {
        return vec![("empty_seen", held(&code.memory).seen.len())];
    }
    if let Some(code) = code.downcast_ref::<ModelFallback>() {
        return vec![
            ("fallback_routes", code.routes.len()),
            ("fallback_tried", held(&code.tried).len()),
        ];
    }
    if let Some(code) = code.downcast_ref::<QueueForOpen>() {
        return vec![("for_open_noted", held(&code.noted).len())];
    }
    if let Some(code) = code.downcast_ref::<GoalContinuation>() {
        let mut found = vec![("goal_seen", held(&code.seen).len())];
        if let Some(tries) = &code.hands.world.tries {
            let tries = held(&tries.held);
            let count =
                |tries: &crate::engine::goaltry::Tries| tries.engines.len() + tries.pending.len();
            found.push(("goal_tries", tries.as_ref().map_or(0, count)));
        }
        return found;
    }
    if let Some(code) = code.downcast_ref::<HeadlessRunCode>() {
        return vec![("headless_routes", code.routes.len())];
    }
    if let Some(code) = code.downcast_ref::<SubagentParent>() {
        let memory = held(&code.memory);
        return vec![
            ("subagent_first_seen", memory.first_seen.len()),
            ("subagent_pending", memory.pending.len()),
        ];
    }
    if let Some(code) = code.downcast_ref::<UsageStop>() {
        let inner = held(&code.inner);
        return vec![
            ("stop_notices", inner.notices.len()),
            ("stop_backoff", inner.backoff.len()),
            ("stop_stopped", inner.stopped.len()),
            ("stop_unsure", inner.unsure.len()),
            ("stop_missing", inner.missing.len()),
        ];
    }
    Vec::new()
}
