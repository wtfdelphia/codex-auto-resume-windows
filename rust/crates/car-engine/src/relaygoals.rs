//! `engine/relaygoals.py`: relay mode's goals - a paused goal in a conversation the Codex app holds, set active again.
//!
//! Only with relay mode on (settings `relay_mode`, off by default), and only from a tick where recovery is on, observe
//! only is off and no quiet hours hold. Each look reads which conversations have a paused goal from Codex's goals
//! database (the backend's [`Backend::paused_goals`], car-codex `goals.rs`: never the goal's words), and for each whose
//! conversation the app holds ("loaded" and nothing else) and which is switched on for recovery, asks Codex's app
//! server to set that existing goal active ([`Backend::set_goal_active`], `thread/goal/set`), then reads the goal back.
//! A conversation is asked at most once every [`GOAL_SPACING`] seconds whatever came of it, and at most
//! [`GOALS_PER_LOOK`] conversations a look. Nothing here sends a continuation.
//!
//! [`Backend::paused_goals`]: crate::seam::Backend::paused_goals
//! [`Backend::set_goal_active`]: crate::seam::Backend::set_goal_active

use car_machine::json::Value;
use car_machine::pyval::Py;
use car_policy::classify::ladder::USAGE_NO_ACCOUNT;

use crate::Engine;
use crate::py;

/// How often one conversation's goal may be set active, at the most.
pub const GOAL_SPACING: f64 = 60.0;
/// How many conversations one look asks.
pub const GOALS_PER_LOOK: usize = 4;
/// Conversations remembered for the spacing, forgotten all at once past this many.
pub const GOALS_REMEMBERED: usize = 1024;
pub const RESUMED: &str = "relay_goal_resumed";
pub const UNCONFIRMED: &str = "relay_goal_unconfirmed";
const ACTIVE: &str = "active";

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
        if self.relay_goal_asked.len() > GOALS_REMEMBERED {
            self.relay_goal_asked.clear();
        }
        // GoalsUnavailable: nothing is set.
        let Ok(Value::Array(paused)) = paused else {
            return Ok(());
        };
        let paused: Vec<(String, String)> = paused.iter().filter_map(pair).collect();
        if paused.is_empty() || !py::truthy(&self.backend.app_identity()?) {
            return Ok(());
        }
        let mut done = 0;
        for (thread_id, goal_id) in paused {
            if done >= GOALS_PER_LOOK {
                break;
            }
            if let Some(last) = self.relay_goal_asked.get(&thread_id)
                && (0.0..GOAL_SPACING).contains(&(now - last))
            {
                continue;
            }
            if !self.store.thread_enabled(&thread_id)? {
                continue;
            }
            if py::text(&self.loaded(&thread_id)?) != Some("loaded") {
                continue;
            }
            self.relay_goal_asked.insert(thread_id.clone(), now);
            done += 1;
            let answered = matches!(
                self.backend.set_goal_active(&thread_id),
                Ok(Value::Bool(true))
            );
            let after = self.backend.goal(&thread_id).ok().as_ref().and_then(pair);
            let resumed = answered
                && after
                    .is_some_and(|(after_goal, status)| after_goal == goal_id && status == ACTIVE);
            self.log(
                Some(&thread_id),
                if resumed { RESUMED } else { UNCONFIRMED },
                Value::Null,
            );
        }
        Ok(())
    }
}
