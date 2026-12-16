//! `engine/relaygoals.py`: relay mode's goals - a paused goal in a conversation the running Codex app does not hold,
//! set active again, and the standard continuation held back while that goal carries the conversation on.
//!
//! Only with relay mode on (settings `relay_mode`, off by default). Both parts follow the advanced edition's goal
//! continuation (advanced `engine/goal.py`) and its measurement M2: a goal set through another app server is NOT seen by
//! the desktop app while the app holds (has loaded) the conversation, and is live once the app loads it again.
//!
//! The look ([`Engine::relay_goals`], once a tick where recovery is on, observe only is off and no quiet hours hold)
//! reads which conversations have a paused goal from Codex's goals database ([`Backend::paused_goals`], car-codex
//! `goals.rs`: which goal and when it last changed, never the goal's words). It acts only where the Codex app is running
//! and core's own loaded look says the app does not hold the conversation - [`APP_FREE_WORD`] ("notLoaded") under the
//! running app, the advanced edition's APP_FREE (routes.rs) - and the conversation is switched on for recovery;
//! "loaded", "elsewhere", "unknown", no app and a look that fails are left alone. Right before the set the look is asked
//! again, fresh, and the set is skipped unless the app still does not hold the conversation; then Codex's app server is
//! asked to set that existing goal active ([`Backend::set_goal_active`], `thread/goal/set`) and the goal is read back.
//! Only the same goal read back active, with the app still not holding the conversation at a third look, is
//! [`RESUMED`]; anything else is [`UNCONFIRMED`], and nothing is tried to undo it. A conversation is asked at most once
//! every [`GOAL_SPACING`] seconds, at most [`GOALS_PER_LOOK`] conversations a look, and at most [`ATTEMPTS_PER_PAUSE`]
//! times for one and the same pause (the goal and its `updated_at_ms`); a new pause is tried afresh.
//!
//! The hold ([`Engine::relay_goal_holds`], from the dispatch at thread_available, before any claim): while a goal the
//! look itself set active ([`RESUMED`]) still reads active, the standard continuation is held back - no send, no claim,
//! the record keeping its state and reason, looked at again after `state_poll_seconds`, its gate recorded as held - for
//! at most [`HOLD_SECONDS`] (the advanced edition's) from the first time it was found so. After that window, or once the
//! goal no longer reads active, the engine goes on exactly as it would.
//!
//! [`Backend::paused_goals`]: crate::seam::Backend::paused_goals
//! [`Backend::set_goal_active`]: crate::seam::Backend::set_goal_active

use car_machine::json::Value;
use car_machine::pyval::Py;
use car_policy::classify::gates::{HELD, PASS, Vector, WAIT, gate};
use car_policy::classify::ladder::USAGE_NO_ACCOUNT;

use crate::py::{self, s};
use crate::{Engine, Row};

/// How often one conversation's goal may be set active, at the most.
pub const GOAL_SPACING: f64 = 60.0;
/// How many conversations one look asks.
pub const GOALS_PER_LOOK: usize = 4;
/// How many times one and the same pause (goal and marker) is tried, at the most.
pub const ATTEMPTS_PER_PAUSE: u32 = 2;
/// Conversations remembered for the spacing, the tries and the hold, each forgotten all at once past this many.
pub const GOALS_REMEMBERED: usize = 1024;
/// How long the standard continuation is held back while a goal this set active is active (advanced `engine/goal.py`).
pub const HOLD_SECONDS: f64 = 600.0;
/// Core's loaded look's word for a conversation the running app does not hold (routes.rs, APP_FREE).
pub const APP_FREE_WORD: &str = "notLoaded";
pub const RESUMED: &str = "relay_goal_resumed";
pub const UNCONFIRMED: &str = "relay_goal_unconfirmed";
pub const HELD_LOG: &str = "relay_goal_held";
const ACTIVE: &str = "active";

/// What the look remembers of one conversation's pause it tried: the goal, its marker and how many times.
#[derive(Clone, Debug, PartialEq)]
pub(crate) struct Tried {
    goal_id: String,
    marker: Value,
    count: u32,
}

/// `[a, b]` of two texts, or None.
fn pair(value: &Value) -> Option<(String, String)> {
    let Value::Array(items) = value else {
        return None;
    };
    match items.as_slice() {
        [first, second] => Some((py::text(first)?.to_owned(), py::text(second)?.to_owned())),
        _ => None,
    }
}

/// `[thread_id, goal_id, updated_at_ms]`, or None.
fn marked(value: &Value) -> Option<(String, String, Value)> {
    let Value::Array(items) = value else {
        return None;
    };
    match items.as_slice() {
        [thread, goal, marker] => Some((
            py::text(thread)?.to_owned(),
            py::text(goal)?.to_owned(),
            marker.clone(),
        )),
        _ => None,
    }
}

/// `_bounded(found)`: forgotten all at once past [`GOALS_REMEMBERED`].
fn bound<K, V>(found: &mut std::collections::HashMap<K, V>) {
    if found.len() > GOALS_REMEMBERED {
        found.clear();
    }
}

impl Engine {
    /// `ladder.usage_holds(values, usage, early)`: whether a usage read holds a continuation back (the dispatch's usage
    /// gate and its recheck before a send) - one that does not say available, unless [`Engine::relay_passes`] lets it
    /// through, never in a look early. A read with no `available` is the KeyError it always was.
    pub(crate) fn usage_holds(&self, usage: &Value, early: bool) -> Py<bool> {
        Ok(!matches!(py::field(usage, "available")?, Value::Bool(true))
            && (early || !self.relay_passes(usage)))
    }

    /// `ladder.relay_passes(values, usage)`: whether a usage read that said neither available nor not passes the usage
    /// gate anyway - only where relay mode is on and Codex refused the read because no account is signed in
    /// (usage_no_account). Every other unknown read, and every read that says unavailable, waits as it always did.
    pub(crate) fn relay_passes(&self, usage: &Value) -> bool {
        let Value::Object(usage) = usage else {
            return false;
        };
        self.relay()
            && matches!(py::get(usage, "available"), Value::Null)
            && py::text(py::get(usage, "reason")) == Some(USAGE_NO_ACCOUNT)
    }

    /// `relay_goals()`: one look, where relay mode is on. Never raises; does nothing with relay mode off.
    pub fn relay_goals(&mut self) {
        if !self.relay() {
            return;
        }
        let _ = car_scheduler::caught(|| self.relay_goals_look());
    }

    /// `_relay_app_free(thread_id, app)`: whether, now, the app `app` still runs and does not hold `thread_id` - a
    /// fresh look; one that fails, no.
    fn relay_app_free(&self, thread_id: &str, app: &Value) -> bool {
        let same = self
            .backend
            .app_identity()
            .is_ok_and(|now| car_machine::pyval::eq(&now, app));
        same && self
            .backend
            .loaded(thread_id, app)
            .is_ok_and(|look| py::text(&look) == Some(APP_FREE_WORD))
    }

    /// `_relay_goals()`.
    fn relay_goals_look(&mut self) -> Py<()> {
        let now = self.now();
        let settings = self.store.settings()?;
        if !py::truthy(py::get(&settings, "enabled"))
            || self.managed.disable_auto_resume
            || self.observing(&settings)
        {
            return Ok(());
        }
        if self.quiet_until(now)?.is_some() {
            return Ok(());
        }
        let Some(paused) = self.backend.paused_goals() else {
            return Ok(());
        };
        bound(&mut self.relay_goal_asked);
        bound(&mut self.relay_goal_tries);
        bound(&mut self.relay_goal_ours);
        // GoalsUnavailable: nothing is set.
        let Ok(Value::Array(paused)) = paused else {
            return Ok(());
        };
        let paused: Vec<(String, String, Value)> = paused.iter().filter_map(marked).collect();
        if paused.is_empty() {
            return Ok(());
        }
        let app = self.backend.app_identity()?;
        if !py::truthy(&app) {
            return Ok(()); // no app running: no conversation is app-free
        }
        let mut done = 0;
        for (thread_id, goal_id, marker) in paused {
            if done >= GOALS_PER_LOOK {
                break;
            }
            if let Some(last) = self.relay_goal_asked.get(&thread_id)
                && (0.0..GOAL_SPACING).contains(&(now - last))
            {
                continue;
            }
            let count = self
                .relay_goal_tries
                .get(&thread_id)
                .filter(|tried| {
                    tried.goal_id == goal_id && car_machine::pyval::eq(&tried.marker, &marker)
                })
                .map_or(0, |tried| tried.count);
            if count >= ATTEMPTS_PER_PAUSE {
                continue;
            }
            if !self.store.thread_enabled(&thread_id)? {
                continue;
            }
            if py::text(&self.loaded(&thread_id)?) != Some(APP_FREE_WORD) {
                continue;
            }
            // M2: the last look before the set, fresh - the app may have just opened the conversation.
            if !self.relay_app_free(&thread_id, &app) {
                continue;
            }
            self.relay_goal_asked.insert(thread_id.clone(), now);
            self.relay_goal_tries.insert(
                thread_id.clone(),
                Tried {
                    goal_id: goal_id.clone(),
                    marker,
                    count: count + 1,
                },
            );
            self.relay_goal_ours.remove(&thread_id);
            done += 1;
            let answered = matches!(
                self.backend.set_goal_active(&thread_id),
                Ok(Value::Bool(true))
            );
            let after = self.backend.goal(&thread_id).ok().as_ref().and_then(pair);
            let resumed = answered
                && after
                    .is_some_and(|(after_goal, status)| after_goal == goal_id && status == ACTIVE)
                && self.relay_app_free(&thread_id, &app);
            if resumed {
                self.relay_goal_ours.insert(thread_id.clone(), goal_id);
                self.relay_goal_held.remove(&thread_id);
            }
            self.log(
                Some(&thread_id),
                if resumed { RESUMED } else { UNCONFIRMED },
                Value::Null,
            );
        }
        Ok(())
    }

    /// `self._plugged("thread_available", row, vector) or self._relay_goal_holds(row, vector)` (engine/dispatch.py): the
    /// plug's P3 at thread_available, then relay mode's hold - out of dispatch.rs, at its pinned length (I15).
    pub(crate) fn available_held(&mut self, row: &Row, vector: &mut Vector) -> Py<bool> {
        Ok(self.plugged("thread_available", row, vector)? || self.relay_goal_holds(row, vector)?)
    }

    /// `_relay_goal_holds(row, vector)`: at thread_available once passed, true - the record held, as the module says -
    /// while a goal relay mode itself set active in `row`'s conversation still reads active, for [`HOLD_SECONDS`] at
    /// most from the first time it was found so. False everywhere else: always with relay mode off, and without a
    /// backend call unless this set the conversation's goal.
    pub(crate) fn relay_goal_holds(&mut self, row: &Row, vector: &mut Vector) -> Py<bool> {
        if self.relay_goal_ours.is_empty() {
            return Ok(false);
        }
        bound(&mut self.relay_goal_held);
        if !self.relay() {
            self.relay_goal_ours.clear();
            self.relay_goal_held.clear();
            return Ok(false);
        }
        let thread_id = s(row, "thread_id");
        let Some(goal_id) = self.relay_goal_ours.get(&thread_id).cloned() else {
            return Ok(false);
        };
        if vector.or_unknown("consent").0 != PASS {
            return Ok(false);
        }
        let after = self.backend.goal(&thread_id).ok().as_ref().and_then(pair);
        let now = self.now();
        let first = self.relay_goal_held.get(&thread_id).copied();
        let over = first.is_some_and(|first| !(0.0..HOLD_SECONDS).contains(&(now - first)));
        let active =
            after.is_some_and(|(after_goal, status)| after_goal == goal_id && status == ACTIVE);
        if !active || over {
            // The goal is no longer carrying it on, or the window is over: the engine's continuation, from now on.
            self.relay_goal_ours.remove(&thread_id);
            self.relay_goal_held.remove(&thread_id);
            return Ok(false);
        }
        if first.is_none() {
            self.relay_goal_held.insert(thread_id.clone(), now);
            self.log(Some(&thread_id), HELD_LOG, Value::Null);
        }
        vector.set("thread_available", gate(WAIT, HELD));
        let (state, last) = (s(row, "state"), py::opt(row, "last_error"));
        let poll = self.options.state_poll_seconds;
        self.wait(row, &state, last.as_deref(), poll, vector)?;
        Ok(true)
    }
}
